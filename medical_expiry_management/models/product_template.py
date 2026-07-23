from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


def _is_sale_inventory_selector(env):
    """Recognize both the current and already-cached Sales selectors."""
    context = env.context
    if context.get("medical_sale_inventory_filter_applied"):
        return False
    if context.get("medical_sale_inventory_only"):
        return True
    return (
        "partner_id" in context
        and "default_uom_id" in context
        and (
            "default_list_price" in context
            or "default_lst_price" in context
        )
    )


def _sale_selector_warehouse_id(env):
    warehouse_id = env.context.get("warehouse_id")
    if isinstance(warehouse_id, (list, tuple)):
        warehouse_id = warehouse_id[0] if warehouse_id else False
    if warehouse_id:
        return warehouse_id
    return env["stock.warehouse"].search(
        [("company_id", "=", env.company.id)],
        limit=1,
    ).id


class ProductTemplate(models.Model):
    _inherit = "product.template"

    is_storable = fields.Boolean(default=True)
    tracking = fields.Selection(default="lot")
    use_expiration_date = fields.Boolean(default=True)

    fefo_ready = fields.Boolean(
        string="FEFO Ready",
        compute="_compute_fefo_ready",
        store=True,
        help="Enabled when the product is tracked and expiration dates are in use.",
    )
    in_transit_qty = fields.Float(
        string="In Transit",
        compute="_compute_transit_availability",
        compute_sudo=True,
        digits="Product Unit of Measure",
        help="Quantity on medical import shipments currently marked In Transit.",
    )
    next_transit_arrival_date = fields.Date(
        string="Expected Arrival",
        compute="_compute_transit_availability",
        compute_sudo=True,
        help="Earliest expected arrival date for a shipment currently in transit.",
    )
    has_in_transit = fields.Boolean(
        string="Has In Transit Stock",
        compute="_compute_transit_availability",
        compute_sudo=True,
        search="_search_has_in_transit",
    )
    @api.depends(
        "product_variant_ids.medical_import_shipment_line_ids.quantity",
        "product_variant_ids.medical_import_shipment_line_ids.uom_id",
        "product_variant_ids.medical_import_shipment_line_ids.shipment_id.state",
        "product_variant_ids.medical_import_shipment_line_ids.shipment_id.expected_arrival_date",
    )
    def _compute_transit_availability(self):
        for product in self:
            product.in_transit_qty = 0.0
            product.next_transit_arrival_date = False
            product.has_in_transit = False
        lines = self.env["medical.import.shipment.line"].sudo().search(
            [
                ("product_id.product_tmpl_id", "in", self.ids),
                ("shipment_id.state", "=", "in_transit"),
            ]
        )
        quantities = {}
        arrival_dates = {}
        for line in lines:
            template = line.product_id.product_tmpl_id
            quantity = line.uom_id._compute_quantity(line.quantity, template.uom_id)
            quantities[template.id] = quantities.get(template.id, 0.0) + quantity
            arrival_date = line.shipment_id.expected_arrival_date
            if arrival_date and (
                template.id not in arrival_dates
                or arrival_date < arrival_dates[template.id]
            ):
                arrival_dates[template.id] = arrival_date

        for product in self:
            product.in_transit_qty = quantities.get(product.id, 0.0)
            product.next_transit_arrival_date = arrival_dates.get(product.id, False)
            product.has_in_transit = product.in_transit_qty > 0

    @api.model
    def _search_has_in_transit(self, operator, value):
        if operator not in ("=", "!=") or not isinstance(value, bool):
            raise NotImplementedError(
                "Has In Transit Stock only supports boolean equality searches."
            )

        lines = self.env["medical.import.shipment.line"].sudo().search(
            [("shipment_id.state", "=", "in_transit")]
        )
        template_ids = lines.product_id.product_tmpl_id.ids
        matches_transit = (operator == "=" and value) or (
            operator == "!=" and not value
        )
        return [("id", "in" if matches_transit else "not in", template_ids)]

    def _search(self, domain, *args, **kwargs):
        if not _is_sale_inventory_selector(self.env):
            return super()._search(domain, *args, **kwargs)

        warehouse_id = _sale_selector_warehouse_id(self.env)
        available_products = (
            self.env["product.product"]
            .sudo()
            .with_company(self.env.company)
            .with_context(
                warehouse_id=warehouse_id,
                medical_sale_inventory_filter_applied=True,
            )
            .search(
                [
                    ("sale_ok", "=", True),
                    ("is_storable", "=", True),
                    ("company_id", "in", [False, self.env.company.id]),
                    ("free_qty", ">", 0),
                ]
            )
        )
        domain = Domain.AND(
            [
                Domain(domain or Domain.TRUE),
                Domain("id", "in", available_products.product_tmpl_id.ids),
            ]
        )
        search_self = self.with_context(
            medical_sale_inventory_filter_applied=True
        )
        return super(ProductTemplate, search_self)._search(
            domain,
            *args,
            **kwargs,
        )

    @api.depends("tracking", "use_expiration_date")
    def _compute_fefo_ready(self):
        for product in self:
            product.fefo_ready = (
                product.tracking != "none" and product.use_expiration_date
            )

    @api.constrains("categ_id", "tracking", "use_expiration_date")
    def _check_medical_expiry_tracking(self):
        invalid_products = self.filtered(
            lambda product: product.categ_id.is_medical_category
            and not product.fefo_ready
        )
        if invalid_products:
            raise ValidationError(
                self.env._(
                    "Medical products must use lot or serial tracking and have "
                    "expiration dates enabled. Please correct: %(products)s",
                    products=", ".join(invalid_products.mapped("display_name")),
                )
            )

    @api.constrains(
        "is_storable", "tracking", "use_expiration_date", "expiration_time"
    )
    def _check_expiration_time(self):
        if self.env.context.get("medical_expiry_allow_missing_shelf_life"):
            return
        invalid_products = self.filtered(
            lambda product: product.is_storable
            and product.tracking != "none"
            and product.use_expiration_date
            and product.expiration_time <= 0
        )
        if invalid_products:
            raise ValidationError(
                self.env._(
                    "Expiration Time must be greater than zero for tracked stock "
                    "products. Enter each medicine's shelf life in days before "
                    "saving: %(products)s",
                    products=", ".join(invalid_products.mapped("display_name")),
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        """Keep service/non-stock products outside the expiry workflow."""
        for vals in vals_list:
            is_service = (
                vals.get("type") == "service"
                or vals.get("detailed_type") == "service"
                or vals.get("is_storable") is False
            )
            if is_service:
                vals["is_storable"] = False
                vals["tracking"] = "none"
                vals["use_expiration_date"] = False
            elif vals.get("tracking") == "none":
                vals["use_expiration_date"] = False
        return super().create(vals_list)

    def write(self, vals):
        """Remove impossible expiry settings when tracking is disabled."""
        is_service = (
            vals.get("type") == "service"
            or vals.get("detailed_type") == "service"
            or vals.get("is_storable") is False
        )
        if is_service:
            vals = dict(
                vals,
                is_storable=False,
                tracking="none",
                use_expiration_date=False,
            )
        elif vals.get("tracking") == "none":
            vals = dict(vals, use_expiration_date=False)
        return super().write(vals)


class ProductProduct(models.Model):
    _inherit = "product.product"

    medical_import_shipment_line_ids = fields.One2many(
        "medical.import.shipment.line",
        "product_id",
        string="Medical Import Shipment Lines",
    )

    def _search(self, domain, *args, **kwargs):
        if not _is_sale_inventory_selector(self.env):
            return super()._search(domain, *args, **kwargs)

        warehouse_id = _sale_selector_warehouse_id(self.env)
        domain = Domain.AND(
            [
                Domain(domain or Domain.TRUE),
                Domain(
                    [
                        ("sale_ok", "=", True),
                        ("is_storable", "=", True),
                        ("company_id", "in", [False, self.env.company.id]),
                        ("free_qty", ">", 0),
                    ]
                ),
            ]
        )
        search_self = self.with_context(
            warehouse_id=warehouse_id,
            medical_sale_inventory_filter_applied=True,
        )
        return super(ProductProduct, search_self)._search(
            domain,
            *args,
            **kwargs,
        )
