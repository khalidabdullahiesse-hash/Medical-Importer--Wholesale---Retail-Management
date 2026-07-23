from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


COMMERCIAL_APPROVAL_TYPES = {
    "discount",
    "margin",
    "credit",
    "high_value",
    "short_expiry",
    "price_floor",
    "mrp_exception",
}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    commercial_status = fields.Selection(
        related="partner_id.commercial_partner_id.commercial_status",
        string="Customer Commercial Status",
        readonly=True,
    )
    commercial_approval_state = fields.Selection(
        [
            ("not_required", "Not Required"),
            ("required", "Required"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("expired", "Expired"),
        ],
        default="not_required",
        required=True,
        tracking=True,
        copy=False,
    )
    gross_profit = fields.Monetary(
        compute="_compute_commercial_metrics",
        store=True,
        currency_field="currency_id",
    )
    margin_percentage = fields.Float(
        compute="_compute_commercial_metrics",
        store=True,
    )
    highest_discount_percentage = fields.Float(
        compute="_compute_commercial_metrics",
        store=True,
    )
    discount_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics",
        store=True,
    )
    margin_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics",
        store=True,
    )
    high_value_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics",
        store=True,
    )
    commercial_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics",
        store=True,
    )
    commercial_trigger_summary = fields.Char(
        compute="_compute_commercial_metrics",
        store=True,
    )
    approval_ids = fields.One2many("medical.sale.approval", "order_id")
    approval_count = fields.Integer(compute="_compute_approval_count")
    approval_request_reason = fields.Text(copy=False)
    open_receivable_amount = fields.Monetary(
        compute="_compute_credit_exposure", currency_field="currency_id"
    )
    overdue_receivable_amount = fields.Monetary(
        compute="_compute_credit_exposure", currency_field="currency_id"
    )
    confirmed_uninvoiced_amount = fields.Monetary(
        compute="_compute_credit_exposure", currency_field="currency_id"
    )
    total_credit_exposure = fields.Monetary(
        compute="_compute_credit_exposure", currency_field="currency_id"
    )
    remaining_credit = fields.Monetary(
        compute="_compute_credit_exposure", currency_field="currency_id"
    )
    credit_approval_required = fields.Boolean(compute="_compute_credit_exposure")
    short_expiry_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics", store=True
    )
    price_floor_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics", store=True
    )
    mrp_exception_approval_required = fields.Boolean(
        compute="_compute_commercial_metrics", store=True
    )
    fefo_override_reason = fields.Text(copy=False)
    return_ids = fields.One2many("medical.sale.return", "order_id")
    return_count = fields.Integer(compute="_compute_return_count")

    @api.depends("return_ids")
    def _compute_return_count(self):
        for order in self:
            order.return_count = len(order.return_ids)

    @api.depends("approval_ids.state")
    def _compute_approval_count(self):
        for order in self:
            order.approval_count = len(order.approval_ids)

    @api.depends("partner_id", "amount_total", "company_id", "currency_id")
    def _compute_credit_exposure(self):
        today = fields.Date.context_today(self)
        for order in self:
            customer = order.partner_id.commercial_partner_id
            order.open_receivable_amount = 0.0
            order.overdue_receivable_amount = 0.0
            order.confirmed_uninvoiced_amount = 0.0
            order.total_credit_exposure = order.amount_total
            order.remaining_credit = customer.payment_credit_limit - order.amount_total
            order.credit_approval_required = False
            if not customer:
                continue
            receivable_lines = self.env["account.move.line"].sudo().search(
                [
                    ("partner_id.commercial_partner_id", "=", customer.id),
                    ("company_id", "=", order.company_id.id),
                    ("account_id.account_type", "=", "asset_receivable"),
                    ("parent_state", "=", "posted"),
                    ("reconciled", "=", False),
                    ("amount_residual", "!=", 0),
                ]
            )
            open_receivable = sum(
                line.company_id.currency_id._convert(
                    line.amount_residual,
                    order.currency_id,
                    order.company_id,
                    today,
                )
                for line in receivable_lines
            )
            overdue = sum(
                line.company_id.currency_id._convert(
                    line.amount_residual,
                    order.currency_id,
                    order.company_id,
                    today,
                )
                for line in receivable_lines
                if line.date_maturity and line.date_maturity < today
            )
            other_orders = self.env["sale.order"].sudo().search(
                [
                    ("id", "!=", order.id or 0),
                    ("partner_id.commercial_partner_id", "=", customer.id),
                    ("company_id", "=", order.company_id.id),
                    ("state", "in", ["sale", "done"]),
                ]
            )
            uninvoiced = sum(
                other.currency_id._convert(
                    max(other.amount_total - other.amount_invoiced, 0.0),
                    order.currency_id,
                    order.company_id,
                    fields.Date.to_date(other.date_order) or today,
                )
                for other in other_orders
            )
            exposure = open_receivable + uninvoiced + order.amount_total
            credit_limit = customer.payment_credit_limit
            order.open_receivable_amount = open_receivable
            order.overdue_receivable_amount = overdue
            order.confirmed_uninvoiced_amount = uninvoiced
            order.total_credit_exposure = exposure
            order.remaining_credit = credit_limit - exposure
            order.credit_approval_required = bool(
                credit_limit and exposure > credit_limit
            )

    @api.depends(
        "amount_untaxed",
        "amount_total",
        "order_line.gross_profit",
        "order_line.discount",
        "order_line.days_to_expiry",
        "order_line.predicted_expiry_date",
        "order_line.below_price_floor",
        "order_line.mrp_exceeded",
        "company_id.medical_max_sales_discount",
        "company_id.medical_minimum_sale_margin",
        "company_id.medical_high_value_sale_amount",
        "credit_approval_required",
    )
    def _compute_commercial_metrics(self):
        for order in self:
            normal_lines = order.order_line.filtered(lambda line: not line.display_type)
            gross_profit = sum(normal_lines.mapped("gross_profit"))
            order.gross_profit = gross_profit
            order.margin_percentage = (
                gross_profit / order.amount_untaxed * 100.0
                if order.amount_untaxed
                else 0.0
            )
            order.highest_discount_percentage = max(
                normal_lines.mapped("discount") or [0.0]
            )
            order.discount_approval_required = (
                order.highest_discount_percentage
                > order.company_id.medical_max_sales_discount
            )
            order.margin_approval_required = bool(normal_lines) and (
                order.margin_percentage
                < order.company_id.medical_minimum_sale_margin
            )
            order.high_value_approval_required = (
                order.amount_total
                > order.company_id.medical_high_value_sale_amount
            )
            order.short_expiry_approval_required = any(
                line.predicted_expiry_date
                and line.days_to_expiry <= order.company_id.medical_short_expiry_days
                for line in normal_lines
            )
            order.price_floor_approval_required = any(normal_lines.mapped("below_price_floor"))
            order.mrp_exception_approval_required = any(normal_lines.mapped("mrp_exceeded"))
            triggers = []
            if order.discount_approval_required:
                triggers.append(self.env._("Discount"))
            if order.margin_approval_required:
                triggers.append(self.env._("Low margin"))
            if order.high_value_approval_required:
                triggers.append(self.env._("High value"))
            if order.credit_approval_required:
                triggers.append(self.env._("Over credit"))
            if order.short_expiry_approval_required:
                triggers.append(self.env._("Short expiry"))
            if order.price_floor_approval_required:
                triggers.append(self.env._("Below price floor"))
            if order.mrp_exception_approval_required:
                triggers.append(self.env._("MRP exception"))
            order.commercial_approval_required = bool(triggers)
            order.commercial_trigger_summary = ", ".join(triggers)

    def _required_approval_types(self):
        self.ensure_one()
        required = []
        if self.discount_approval_required:
            required.append("discount")
        if self.margin_approval_required:
            required.append("margin")
        if self.credit_approval_required:
            required.append("credit")
        if self.high_value_approval_required:
            required.append("high_value")
        if self.short_expiry_approval_required:
            required.append("short_expiry")
        if self.price_floor_approval_required:
            required.append("price_floor")
        if self.mrp_exception_approval_required:
            required.append("mrp_exception")
        return required

    def action_submit_commercial_approval(self):
        for order in self:
            required = order._required_approval_types()
            if not required:
                order.commercial_approval_state = "not_required"
                continue
            if not order.approval_request_reason:
                raise ValidationError(self.env._("Enter an approval request reason."))
            previous = order.approval_ids.filtered(
                lambda approval: approval.is_current
                and approval.approval_type in COMMERCIAL_APPROVAL_TYPES
            )
            previous.filtered(lambda approval: approval.state == "pending").write(
                {"state": "cancelled", "is_current": False}
            )
            previous.filtered(lambda approval: approval.state != "cancelled").write(
                {"is_current": False}
            )
            values = {
                "discount": (
                    order.highest_discount_percentage,
                    order.company_id.medical_max_sales_discount,
                ),
                "margin": (
                    order.margin_percentage,
                    order.company_id.medical_minimum_sale_margin,
                ),
                "credit": (
                    order.total_credit_exposure,
                    order.partner_id.commercial_partner_id.payment_credit_limit,
                ),
                "high_value": (
                    order.amount_total,
                    order.company_id.medical_high_value_sale_amount,
                ),
                "short_expiry": (
                    min(
                        order.order_line.filtered("predicted_expiry_date").mapped(
                            "days_to_expiry"
                        )
                        or [0]
                    ),
                    order.company_id.medical_short_expiry_days,
                ),
                "price_floor": (
                    min(order.order_line.filtered("below_price_floor").mapped("net_unit_price") or [0.0]),
                    max(order.order_line.filtered("below_price_floor").mapped("price_floor") or [0.0]),
                ),
                "mrp_exception": (
                    max(order.order_line.filtered("mrp_exceeded").mapped("net_unit_price") or [0.0]),
                    max(order.order_line.filtered("mrp_exceeded").mapped("maximum_retail_price") or [0.0]),
                ),
            }
            for approval_type in required:
                trigger, threshold = values[approval_type]
                self.env["medical.sale.approval"].create(
                    {
                        "order_id": order.id,
                        "approval_type": approval_type,
                        "reason": order.approval_request_reason,
                        "trigger_value": trigger,
                        "threshold_value": threshold,
                        "price_snapshot": min(
                            order.order_line.filtered(lambda line: not line.display_type).mapped("net_unit_price")
                            or [0.0]
                        ),
                        "cost_snapshot": sum(
                            line.unit_cost * line.product_uom_qty
                            for line in order.order_line.filtered(
                                lambda line: not line.display_type
                            )
                        ),
                        "pricelist_snapshot": order.pricelist_id.display_name,
                    }
                )
            order.commercial_approval_state = "pending"
        return True

    def action_submit_fefo_override(self):
        for order in self:
            if not order.fefo_override_reason:
                raise ValidationError(self.env._("Enter the FEFO override reason."))
            previous = order.approval_ids.filtered(
                lambda approval: approval.approval_type == "fefo_override"
                and approval.is_current
            )
            previous.filtered(lambda approval: approval.state == "pending").write(
                {"state": "cancelled", "is_current": False}
            )
            previous.filtered(lambda approval: approval.state != "cancelled").write(
                {"is_current": False}
            )
            self.env["medical.sale.approval"].create(
                {
                    "order_id": order.id,
                    "approval_type": "fefo_override",
                    "reason": order.fefo_override_reason,
                }
            )
            order.commercial_approval_state = "pending"
        return True

    def _refresh_commercial_approval_state(self):
        for order in self:
            current = order.approval_ids.filtered(
                lambda approval: approval.is_current
                and approval.approval_type
                in COMMERCIAL_APPROVAL_TYPES | {"fefo_override"}
                and approval.state != "cancelled"
            )
            if any(approval.state == "rejected" for approval in current):
                order.commercial_approval_state = "rejected"
            elif current and all(approval.state == "approved" for approval in current):
                order.commercial_approval_state = "approved"
            elif current:
                order.commercial_approval_state = "pending"
            else:
                order.commercial_approval_state = (
                    "required" if order._required_approval_types() else "not_required"
                )

    def _expire_commercial_approval(self):
        self.filtered(
            lambda order: order.commercial_approval_state == "approved"
        ).with_context(skip_medical_approval_expiry=True).write(
            {"commercial_approval_state": "expired"}
        )

    def _sync_required_approval_state(self):
        """Show that detected controls require submission before they are pending."""
        for order in self:
            required = bool(order._required_approval_types())
            if required and order.commercial_approval_state in (False, "not_required"):
                order.with_context(skip_medical_approval_sync=True).write(
                    {"commercial_approval_state": "required"}
                )
            elif not required and order.commercial_approval_state == "required":
                order.with_context(skip_medical_approval_sync=True).write(
                    {"commercial_approval_state": "not_required"}
                )

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._sync_required_approval_state()
        return orders

    def write(self, vals):
        sensitive_fields = {
            "partner_id",
            "pricelist_id",
            "payment_term_id",
            "warehouse_id",
        }
        result = super().write(vals)
        if (
            sensitive_fields.intersection(vals)
            and not self.env.context.get("skip_medical_approval_expiry")
        ):
            self._expire_commercial_approval()
        if not self.env.context.get("skip_medical_approval_sync"):
            self._sync_required_approval_state()
        return result

    def action_view_commercial_approvals(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Sales Approvals"),
            "res_model": "medical.sale.approval",
            "view_mode": "list,form",
            "domain": [("order_id", "=", self.id)],
            "context": {"default_order_id": self.id},
        }

    def action_view_medical_returns(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Medical Sales Returns"),
            "res_model": "medical.sale.return",
            "view_mode": "list,form",
            "domain": [("order_id", "=", self.id)],
            "context": {"default_order_id": self.id},
        }

    def action_start_medical_return(self):
        self.ensure_one()
        delivered_pickings = self.picking_ids.filtered(
            lambda picking: picking.state == "done"
            and picking.picking_type_code == "outgoing"
        )
        if not delivered_pickings:
            raise ValidationError(
                self.env._("Complete a customer delivery before starting a medical return.")
            )
        picking = delivered_pickings.sorted(
            lambda record: (record.date_done or fields.Datetime.now(), record.id),
            reverse=True,
        )[:1]
        invoice = self.invoice_ids.filtered(
            lambda move: move.move_type == "out_invoice" and move.state == "posted"
        ).sorted(lambda move: (move.invoice_date or fields.Date.today(), move.id), reverse=True)[:1]
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("New Medical Sales Return"),
            "res_model": "medical.sale.return",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_order_id": self.id,
                "default_original_picking_id": picking.id,
                "default_original_invoice_id": invoice.id,
            },
        }

    def _create_invoices(self, grouped=False, final=False, date=None):
        for order in self:
            for line in order.order_line.filtered(
                lambda item: not item.display_type
                and not item.is_downpayment
                and item.product_id.is_storable
                and item.qty_to_invoice > 0
            ):
                remaining_delivered = max(line.qty_delivered - line.qty_invoiced, 0.0)
                if float_compare(
                    line.qty_to_invoice,
                    remaining_delivered,
                    precision_rounding=line.product_uom_id.rounding,
                ) > 0:
                    raise ValidationError(
                        self.env._(
                            "Invoice quantity for %(product)s (%(invoice_qty)s) exceeds the delivered, not-yet-invoiced quantity (%(delivered_qty)s).",
                            product=line.product_id.display_name,
                            invoice_qty=line.qty_to_invoice,
                            delivered_qty=remaining_delivered,
                        )
                    )
        return super()._create_invoices(grouped=grouped, final=final, date=date)

    def _check_medical_customer_eligibility(self):
        for order in self:
            customer = order.partner_id.commercial_partner_id
            if customer.commercial_status != "active":
                raise ValidationError(
                    self.env._(
                        "Customer %(customer)s is not approved for sales. Current status: %(status)s.",
                        customer=customer.display_name,
                        status=dict(customer._fields["commercial_status"].selection).get(
                            customer.commercial_status
                        ),
                    )
                )

    def _check_medical_pricing_eligibility(self):
        for order in self:
            customer = order.partner_id.commercial_partner_id
            expected_pricelist = order.company_id._medical_pricelist_for_channel(
                customer.sales_channel
            )
            if (
                order.company_id.medical_enforce_pricelist_channel
                and expected_pricelist
                and order.pricelist_id != expected_pricelist
            ):
                raise ValidationError(
                    self.env._(
                        "Customer %(customer)s must use the %(pricelist)s pricelist for the %(channel)s channel.",
                        customer=customer.display_name,
                        pricelist=expected_pricelist.display_name,
                        channel=customer.sales_channel,
                    )
                )
            for line in order.order_line.filtered(lambda item: not item.display_type and item.product_id):
                if line.product_id.is_storable and line.product_id.medical_pricing_state != "approved":
                    raise ValidationError(
                        self.env._(
                            "Product %(product)s does not have approved pricing.",
                            product=line.product_id.display_name,
                        )
                    )
                if line.product_id.is_storable and line.unit_cost <= 0:
                    raise ValidationError(
                        self.env._(
                            "Product %(product)s has no approved landed cost.",
                            product=line.product_id.display_name,
                        )
                    )
                if line.net_unit_price <= 0 and not line.free_of_charge:
                    raise ValidationError(
                        self.env._(
                            "Product %(product)s has a zero or negative sales price.",
                            product=line.product_id.display_name,
                        )
                    )
                if line.free_of_charge and not line.free_of_charge_reason:
                    raise ValidationError(self.env._("Enter a reason for every free-of-charge line."))
                if line.manual_price_override and not line.manual_price_override_reason:
                    raise ValidationError(self.env._("Enter a reason for every manual price override."))
            expired = customer._expired_commercial_licenses()
            if expired:
                raise ValidationError(
                    self.env._(
                        "Customer %(customer)s has expired commercial documents: %(licenses)s.",
                        customer=customer.display_name,
                        licenses=", ".join(expired),
                    )
                )

    def action_confirm(self):
        self._check_medical_customer_eligibility()
        self._check_medical_pricing_eligibility()
        for order in self:
            if order._required_approval_types() and order.commercial_approval_state != "approved":
                raise ValidationError(
                    self.env._("Commercial approval is required before this order can be confirmed.")
                )
        return super().action_confirm()


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    unit_cost = fields.Monetary(
        string="Landed Cost Snapshot",
        currency_field="currency_id",
        groups="medical_sales_control.group_medical_sales_customer_approver",
        copy=True,
    )
    gross_profit = fields.Monetary(
        compute="_compute_profitability",
        store=True,
        currency_field="currency_id",
        groups="medical_sales_control.group_medical_sales_customer_approver",
    )
    margin_percentage = fields.Float(
        compute="_compute_profitability",
        store=True,
        groups="medical_sales_control.group_medical_sales_customer_approver",
    )
    cost_snapshot_date = fields.Date(readonly=True, copy=True)
    pricing_exchange_rate_date = fields.Date(readonly=True, copy=True)
    price_source = fields.Char(compute="_compute_pricing_controls", store=True)
    net_unit_price = fields.Monetary(
        compute="_compute_pricing_controls", store=True, currency_field="currency_id"
    )
    price_floor = fields.Monetary(
        compute="_compute_pricing_controls",
        store=True,
        currency_field="currency_id",
        groups="medical_sales_control.group_medical_sales_customer_approver",
    )
    below_price_floor = fields.Boolean(compute="_compute_pricing_controls", store=True)
    maximum_retail_price = fields.Monetary(
        compute="_compute_pricing_controls", store=True, currency_field="currency_id"
    )
    mrp_exceeded = fields.Boolean(compute="_compute_pricing_controls", store=True)
    manual_price_override = fields.Boolean(compute="_compute_pricing_controls", store=True)
    manual_price_override_reason = fields.Char(copy=False)
    free_of_charge = fields.Boolean(copy=False)
    free_of_charge_reason = fields.Char(copy=False)

    @api.depends(
        "price_unit",
        "discount",
        "product_uom_qty",
        "unit_cost",
        "product_id.medical_minimum_margin",
        "product_id.max_retail_price",
        "company_id.medical_minimum_sale_margin",
        "company_id.medical_enforce_max_retail_price",
        "order_id.date_order",
        "currency_id",
        "pricelist_item_id",
        "technical_price_unit",
        "free_of_charge",
    )
    def _compute_pricing_controls(self):
        for line in self:
            line.net_unit_price = line.price_unit * (1.0 - (line.discount or 0.0) / 100.0)
            margin = (
                line.product_id.medical_minimum_margin
                or line.company_id.medical_minimum_sale_margin
            )
            line.price_floor = (
                line.unit_cost / (1.0 - margin / 100.0)
                if line.unit_cost and 0.0 <= margin < 100.0
                else 0.0
            )
            line.below_price_floor = bool(
                line.product_id and not line.free_of_charge and line.net_unit_price < line.price_floor
            )
            maximum = line.product_id.max_retail_price
            if maximum and line.currency_id and line.company_id.currency_id != line.currency_id:
                maximum = line.company_id.currency_id._convert(
                    maximum,
                    line.currency_id,
                    line.company_id,
                    fields.Date.to_date(line.order_id.date_order)
                    or fields.Date.context_today(line),
                )
            line.maximum_retail_price = maximum
            line.mrp_exceeded = bool(
                line.company_id.medical_enforce_max_retail_price
                and maximum > 0
                and line.net_unit_price > maximum
            )
            line.manual_price_override = bool(
                line.product_id
                and line.currency_id.compare_amounts(line.price_unit, line.technical_price_unit)
            )
            rule = line.pricelist_item_id
            if line.manual_price_override:
                line.price_source = self.env._("Manual override")
            elif rule and rule.medical_contract_reference:
                line.price_source = self.env._(
                    "Contract %(reference)s", reference=rule.medical_contract_reference
                )
            elif rule:
                line.price_source = rule.display_name
            elif line.order_id.pricelist_id:
                line.price_source = line.order_id.pricelist_id.display_name
            else:
                line.price_source = self.env._("Product sales price")

    @api.depends("product_id", "order_id.warehouse_id", "order_id.company_id")
    def _compute_predicted_lot(self):
        """Predict only released, unexpired stock available in this warehouse."""
        super()._compute_predicted_lot()
        now = fields.Datetime.now()
        for line in self:
            line.predicted_lot_id = False
            line.predicted_expiry_date = False
            if not line.product_id or line.product_id.tracking == "none":
                continue
            warehouse = line.order_id.warehouse_id
            quants = self.env["stock.quant"].sudo().search(
                [
                    ("product_id", "=", line.product_id.id),
                    ("company_id", "=", line.order_id.company_id.id),
                    ("location_id", "child_of", warehouse.view_location_id.id),
                    ("location_id.usage", "=", "internal"),
                    ("lot_id", "!=", False),
                    ("lot_id.quality_status", "=", "released"),
                    ("lot_id.expiration_date", ">", now),
                    ("quantity", ">", 0),
                ]
            ).filtered(lambda quant: quant.quantity - quant.reserved_quantity > 0)
            quant = quants.sorted(
                lambda item: (item.lot_id.expiration_date, item.lot_id.id)
            )[:1]
            line.predicted_lot_id = quant.lot_id
            line.predicted_expiry_date = (
                fields.Date.to_date(quant.lot_id.expiration_date) if quant else False
            )

    @api.depends(
        "product_uom_qty",
        "price_subtotal",
        "unit_cost",
    )
    def _compute_profitability(self):
        for line in self:
            if line.display_type or not line.product_id:
                line.gross_profit = 0.0
                line.margin_percentage = 0.0
                continue
            total_cost = line.unit_cost * line.product_uom_qty
            line.gross_profit = line.price_subtotal - total_cost
            line.margin_percentage = (
                line.gross_profit / line.price_subtotal * 100.0
                if line.price_subtotal
                else 0.0
            )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._capture_medical_cost_snapshot()
        orders = lines.mapped("order_id")
        orders._expire_commercial_approval()
        orders._sync_required_approval_state()
        return lines

    def write(self, vals):
        orders = self.mapped("order_id")
        result = super().write(vals)
        if {"product_id", "product_uom_id", "company_id"}.intersection(vals):
            self._capture_medical_cost_snapshot()
        if {"product_id", "product_uom_qty", "product_uom_id", "price_unit", "discount"}.intersection(vals):
            orders._expire_commercial_approval()
            orders._sync_required_approval_state()
        return result

    def _capture_medical_cost_snapshot(self):
        for line in self.filtered(lambda item: item.product_id and not item.display_type):
            product = line.product_id.with_company(line.company_id)
            unit_cost = product.uom_id._compute_price(
                product.standard_price,
                line.product_uom_id or product.uom_id,
            )
            rate_date = (
                fields.Date.to_date(line.order_id.date_order)
                or fields.Date.context_today(line)
            )
            if line.currency_id and line.company_id.currency_id != line.currency_id:
                unit_cost = line.company_id.currency_id._convert(
                    unit_cost,
                    line.currency_id,
                    line.company_id,
                    rate_date,
                )
            line.with_context(skip_medical_cost_capture=True).write(
                {
                    "unit_cost": unit_cost,
                    "cost_snapshot_date": product.medical_cost_effective_date
                    or fields.Date.context_today(line),
                    "pricing_exchange_rate_date": rate_date,
                }
            )

    def unlink(self):
        orders = self.mapped("order_id")
        result = super().unlink()
        orders._expire_commercial_approval()
        orders._sync_required_approval_state()
        return result
