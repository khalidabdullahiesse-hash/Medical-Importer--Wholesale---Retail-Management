from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare


EXPIRY_URGENCY_SELECTION = [
    ("critical", "Critical"),
    ("warning", "Warning"),
    ("ok", "OK"),
    ("none", "No Expiry"),
]


class SaleOrder(models.Model):
    _inherit = "sale.order"

    available_inventory_product_ids = fields.Many2many(
        "product.product",
        string="Available Inventory Products",
        compute="_compute_available_inventory_products",
        compute_sudo=True,
    )
    available_inventory_product_template_ids = fields.Many2many(
        "product.template",
        string="Available Inventory Product Templates",
        compute="_compute_available_inventory_products",
        compute_sudo=True,
    )

    @api.depends("warehouse_id", "company_id")
    def _compute_available_inventory_products(self):
        available_by_warehouse = {}
        for order in self:
            company = order.company_id or self.env.company
            warehouse = order.warehouse_id
            cache_key = (company.id, warehouse.id)
            if cache_key not in available_by_warehouse:
                products = (
                    self.env["product.product"]
                    .sudo()
                    .with_company(company)
                    .with_context(warehouse_id=warehouse.id)
                    .search(
                        [
                            ("sale_ok", "=", True),
                            ("is_storable", "=", True),
                            ("company_id", "in", [False, company.id]),
                            ("free_qty", ">", 0),
                        ]
                    )
                )
                available_by_warehouse[cache_key] = products

            products = available_by_warehouse[cache_key]
            order.available_inventory_product_ids = products
            order.available_inventory_product_template_ids = (
                products.product_tmpl_id
            )

    @api.constrains("warehouse_id")
    def _check_warehouse_inventory_availability(self):
        self._check_inventory_availability()

    def _check_inventory_availability(self):
        """Allow quotations to contain only quantities available for sale."""
        for order in self.filtered(lambda sale: sale.state in ("draft", "sent")):
            requested_by_product = {}
            for line in order.order_line:
                if line.display_type or line.is_downpayment or not line.product_id:
                    continue

                product = line.product_id
                if not product.sale_ok or not product.is_storable:
                    raise ValidationError(
                        self.env._(
                            "Only sellable inventory products can be added to a sales "
                            "order. %(product)s is not an inventory product.",
                            product=product.display_name,
                        )
                    )

                line_uom = line.product_uom_id or product.uom_id
                requested_qty = line_uom._compute_quantity(
                    line.product_uom_qty,
                    product.uom_id,
                )
                requested_by_product[product.id] = (
                    product,
                    requested_by_product.get(product.id, (product, 0.0))[1]
                    + requested_qty,
                )

            if not requested_by_product:
                continue

            company = order.company_id or self.env.company
            warehouse = order.warehouse_id
            available_products = (
                self.env["product.product"]
                .sudo()
                .with_company(company)
                .with_context(warehouse_id=warehouse.id)
                .browse(requested_by_product)
            )
            # Product quantities are non-stored context-dependent fields. Refresh
            # them so confirmation always sees stock changes made after the quote.
            available_products.invalidate_recordset(["free_qty"])
            available_by_product = {
                product.id: product.free_qty for product in available_products
            }

            for product, requested_qty in requested_by_product.values():
                available_qty = available_by_product.get(product.id, 0.0)
                rounding = product.uom_id.rounding
                if float_compare(
                    available_qty,
                    0.0,
                    precision_rounding=rounding,
                ) <= 0:
                    raise ValidationError(
                        self.env._(
                            "%(product)s cannot be added because it has no available "
                            "stock in %(warehouse)s.",
                            product=product.display_name,
                            warehouse=warehouse.display_name,
                        )
                    )
                if float_compare(
                    requested_qty,
                    available_qty,
                    precision_rounding=rounding,
                ) > 0:
                    raise ValidationError(
                        self.env._(
                            "The requested quantity for %(product)s is greater than "
                            "the stock available in %(warehouse)s.\n"
                            "Available: %(available)s %(uom)s\n"
                            "Requested: %(requested)s %(uom)s",
                            product=product.display_name,
                            warehouse=warehouse.display_name,
                            available=available_qty,
                            requested=requested_qty,
                            uom=product.uom_id.display_name,
                        )
                    )

    def action_confirm(self):
        self._check_inventory_availability()
        return super().action_confirm()


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    lot_id = fields.Many2one(
        "stock.lot",
        string="Confirmed Batch",
        compute="_compute_confirmed_lot",
        compute_sudo=True,
    )
    expiry_date = fields.Date(
        string="Confirmed Expiry",
        compute="_compute_confirmed_lot",
        compute_sudo=True,
    )
    predicted_lot_id = fields.Many2one(
        "stock.lot",
        string="Predicted Batch",
        compute="_compute_predicted_lot",
        compute_sudo=True,
    )
    predicted_expiry_date = fields.Date(
        string="Predicted Expiry",
        compute="_compute_predicted_lot",
        compute_sudo=True,
    )
    days_to_expiry = fields.Integer(
        string="Days Until Expiry",
        compute="_compute_days_to_expiry",
    )
    expiry_urgency = fields.Selection(
        EXPIRY_URGENCY_SELECTION,
        string="Expiry Urgency",
        compute="_compute_expiry_urgency",
    )

    @api.constrains("product_id", "product_uom_qty", "product_uom_id")
    def _check_inventory_product_and_quantity(self):
        self.mapped("order_id")._check_inventory_availability()

    @api.onchange("product_id", "product_uom_qty", "product_uom_id")
    def _onchange_inventory_product_and_quantity(self):
        self.mapped("order_id")._check_inventory_availability()

    @api.depends(
        "move_ids.state",
        "move_ids.move_line_ids.lot_id",
        "move_ids.move_line_ids.lot_id.expiration_date",
        "move_ids.move_line_ids.state",
    )
    def _compute_confirmed_lot(self):
        for line in self:
            validated_lines = line.move_ids.filtered(
                lambda move: move.state == "done"
            ).move_line_ids.filtered("lot_id")
            line.lot_id = validated_lines.lot_id[:1]
            line.expiry_date = (
                fields.Date.to_date(line.lot_id.expiration_date)
                if line.lot_id.expiration_date
                else False
            )

    @api.depends("product_id", "order_id.company_id")
    def _compute_predicted_lot(self):
        for line in self:
            line.predicted_lot_id = False
            line.predicted_expiry_date = False
            if not line.product_id or line.product_id.tracking == "none":
                continue

            lot = self.env["stock.lot"].sudo().search(
                [
                    ("product_id", "=", line.product_id.id),
                    ("company_id", "in", [False, line.order_id.company_id.id]),
                    ("expiration_date", "!=", False),
                    ("product_qty", ">", 0),
                ],
                order="expiration_date, id",
                limit=1,
            )
            line.predicted_lot_id = lot
            line.predicted_expiry_date = (
                fields.Date.to_date(lot.expiration_date)
                if lot.expiration_date
                else False
            )

    @api.depends("expiry_date", "predicted_expiry_date")
    def _compute_days_to_expiry(self):
        today = fields.Date.context_today(self)
        for line in self:
            expiry_date = line.expiry_date or line.predicted_expiry_date
            line.days_to_expiry = (
                (expiry_date - today).days if expiry_date else False
            )

    @api.depends("days_to_expiry", "expiry_date", "predicted_expiry_date")
    def _compute_expiry_urgency(self):
        for line in self:
            if not (line.expiry_date or line.predicted_expiry_date):
                line.expiry_urgency = "none"
            elif line.days_to_expiry <= 30:
                line.expiry_urgency = "critical"
            elif line.days_to_expiry <= 90:
                line.expiry_urgency = "warning"
            else:
                line.expiry_urgency = "ok"


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    manufacturing_date = fields.Date(
        string="Manufacturing / Issue Date",
        compute="_compute_manufacturing_date",
        store=True,
        readonly=False,
        copy=False,
        help="Manufacturing or issue date supplied for the received batch.",
    )
    days_to_expiry = fields.Integer(
        string="Days Until Expiry",
        compute="_compute_delivery_expiry",
    )
    expiry_urgency = fields.Selection(
        EXPIRY_URGENCY_SELECTION,
        string="Expiry Urgency",
        compute="_compute_delivery_expiry",
    )

    @api.depends("lot_id.manufacturing_date")
    def _compute_manufacturing_date(self):
        for move_line in self:
            if move_line.lot_id:
                move_line.manufacturing_date = move_line.lot_id.manufacturing_date
            elif not move_line.manufacturing_date:
                move_line.manufacturing_date = False

    def _prepare_new_lot_vals(self):
        vals = super()._prepare_new_lot_vals()
        if self.manufacturing_date:
            vals["manufacturing_date"] = self.manufacturing_date
        if self.lot_name:
            vals["supplier_batch_number"] = self.lot_name
        return vals

    @api.depends(
        "expiration_date",
        "lot_id.expiration_date",
        "move_id.sale_line_id.expiry_date",
        "move_id.sale_line_id.predicted_expiry_date",
    )
    def _compute_delivery_expiry(self):
        today = fields.Date.context_today(self)
        for move_line in self:
            sale_line = move_line.move_id.sale_line_id
            lot_expiration = (
                move_line.lot_id.expiration_date or move_line.expiration_date
            )
            expiry_date = (
                fields.Date.to_date(lot_expiration)
                if lot_expiration
                else sale_line.expiry_date or sale_line.predicted_expiry_date
            )
            if not expiry_date:
                move_line.days_to_expiry = False
                move_line.expiry_urgency = "none"
                continue

            days_to_expiry = (expiry_date - today).days
            move_line.days_to_expiry = days_to_expiry
            if days_to_expiry <= 30:
                move_line.expiry_urgency = "critical"
            elif days_to_expiry <= 90:
                move_line.expiry_urgency = "warning"
            else:
                move_line.expiry_urgency = "ok"
