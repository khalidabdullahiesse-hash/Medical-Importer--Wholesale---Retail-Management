from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.float_utils import float_compare


class MedicalSaleReturn(models.Model):
    _name = "medical.sale.return"
    _description = "Medical Sales Return"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "request_date desc, id desc"

    name = fields.Char(default="New", readonly=True, copy=False, index=True)
    order_id = fields.Many2one("sale.order", required=True, ondelete="restrict", tracking=True)
    partner_id = fields.Many2one(related="order_id.partner_id", store=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True)
    warehouse_id = fields.Many2one(related="order_id.warehouse_id", store=True)
    original_picking_id = fields.Many2one(
        "stock.picking",
        domain="[('sale_id', '=', order_id), ('state', '=', 'done')]",
        tracking=True,
    )
    original_invoice_id = fields.Many2one(
        "account.move",
        domain="[('invoice_origin', '=', order_id.name), ('move_type', '=', 'out_invoice')]",
        tracking=True,
    )
    return_picking_id = fields.Many2one("stock.picking", readonly=True, copy=False)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("received", "Received in Quarantine"),
            ("credited", "Credited"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )
    request_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    requested_by_id = fields.Many2one(
        "res.users", default=lambda self: self.env.user, readonly=True
    )
    reason = fields.Text(required=True, tracking=True)
    decision_note = fields.Text(tracking=True)
    approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)
    line_ids = fields.One2many("medical.sale.return.line", "return_id", copy=True)
    approval_id = fields.Many2one("medical.sale.approval", readonly=True, copy=False)
    credit_note_ids = fields.One2many("account.move", "medical_sale_return_id")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "medical.sale.return"
                ) or "New"
        return super().create(vals_list)

    def _check_completed_delivery(self):
        """Ensure the return is tied to a real completed delivery for its order."""
        for record in self:
            picking = record.original_picking_id
            if (
                not picking
                or picking.state != "done"
                or picking.picking_type_code != "outgoing"
                or picking not in record.order_id.picking_ids
            ):
                raise ValidationError(
                    self.env._(
                        "Select a completed customer delivery from this Sales order before processing the return."
                    )
                )

    def _check_return_quantities(self):
        """Reject products, lots, or cumulative quantities not present on the delivery."""
        for record in self:
            delivered = defaultdict(float)
            for move_line in record.original_picking_id.move_line_ids.filtered(
                lambda line: line.quantity > 0
            ):
                quantity = move_line.product_uom_id._compute_quantity(
                    move_line.quantity, move_line.product_id.uom_id
                )
                delivered[(move_line.product_id.id, move_line.lot_id.id)] += quantity

            previously_returned = defaultdict(float)
            prior_lines = self.env["medical.sale.return.line"].search(
                [
                    ("return_id", "!=", record.id),
                    ("return_id.original_picking_id", "=", record.original_picking_id.id),
                    ("return_id.state", "not in", ("rejected", "cancelled")),
                ]
            )
            for prior in prior_lines:
                quantity = prior.product_uom_id._compute_quantity(
                    prior.quantity, prior.product_id.uom_id
                )
                previously_returned[(prior.product_id.id, prior.lot_id.id)] += quantity

            requested = defaultdict(float)
            for line in record.line_ids:
                key = (line.product_id.id, line.lot_id.id)
                requested[key] += line.quantity
                if float_compare(
                    requested[key] + previously_returned[key],
                    delivered[key],
                    precision_rounding=line.product_uom_id.rounding,
                ) > 0:
                    raise ValidationError(
                        self.env._(
                            "Cumulative return quantity for %(product)s, lot %(lot)s exceeds the quantity on delivery %(delivery)s.",
                            product=line.product_id.display_name,
                            lot=line.lot_id.name,
                            delivery=record.original_picking_id.name,
                        )
                    )

    def _check_return_eligibility(self):
        self._check_completed_delivery()
        self._check_return_quantities()

    def action_submit(self):
        for record in self:
            if record.state != "draft":
                raise ValidationError(self.env._("Only draft returns can be submitted."))
            if not record.line_ids:
                raise ValidationError(self.env._("Add at least one return line."))
            record._check_return_eligibility()
            approval = self.env["medical.sale.approval"].create(
                {
                    "order_id": record.order_id.id,
                    "return_id": record.id,
                    "approval_type": "return",
                    "reason": record.reason,
                }
            )
            record.write({"state": "pending", "approval_id": approval.id})
        return True

    def action_approve(self):
        if not self.env.user.has_group(
            "medical_sales_control.group_medical_sales_commercial_approver"
        ):
            raise AccessError(self.env._("Only a commercial approver can approve returns."))
        for record in self:
            if record.state != "pending":
                raise ValidationError(self.env._("Only pending returns can be approved."))
            record._check_return_eligibility()
            record.approval_id.action_approve()
            record.write(
                {
                    "state": "approved",
                    "approved_by_id": self.env.user.id,
                    "approved_date": fields.Datetime.now(),
                }
            )
        return True

    def action_reject(self):
        if not self.env.user.has_group(
            "medical_sales_control.group_medical_sales_commercial_approver"
        ):
            raise AccessError(self.env._("Only a commercial approver can reject returns."))
        for record in self:
            record.approval_id.action_reject()
            record.state = "rejected"
        return True

    def action_receive_to_quarantine(self):
        for record in self:
            if record.state != "approved":
                raise ValidationError(self.env._("The return must be approved before receipt."))
            record._check_return_eligibility()
            quarantine = record.warehouse_id.wh_qc_stock_loc_id
            if not quarantine:
                raise ValidationError(self.env._("Configure the warehouse quarantine location."))
            picking = self.env["stock.picking"].create(
                {
                    "picking_type_id": record.warehouse_id.in_type_id.id,
                    "partner_id": record.partner_id.id,
                    "location_id": self.env.ref("stock.stock_location_customers").id,
                    "location_dest_id": quarantine.id,
                    "origin": record.name,
                }
            )
            moves = self.env["stock.move"]
            for line in record.line_ids:
                moves |= self.env["stock.move"].create(
                    {
                        "picking_id": picking.id,
                        "product_id": line.product_id.id,
                        "product_uom_qty": line.quantity,
                        "product_uom": line.product_uom_id.id,
                        "location_id": picking.location_id.id,
                        "location_dest_id": quarantine.id,
                    }
                )
            picking.action_confirm()
            for line, move in zip(record.line_ids, moves):
                move.move_line_ids.unlink()
                self.env["stock.move.line"].create(
                    {
                        "move_id": move.id,
                        "picking_id": picking.id,
                        "product_id": line.product_id.id,
                        "product_uom_id": line.product_uom_id.id,
                        "location_id": picking.location_id.id,
                        "location_dest_id": quarantine.id,
                        "lot_id": line.lot_id.id,
                        "quantity": line.quantity,
                        "picked": True,
                    }
                )
                line.lot_id.quality_status = "quarantine"
            picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
            if picking.state != "done":
                raise ValidationError(
                    self.env._("The quarantine receipt was not completed; the return remains approved.")
                )
            record.write({"return_picking_id": picking.id, "state": "received"})
        return True


class MedicalSaleReturnLine(models.Model):
    _name = "medical.sale.return.line"
    _description = "Medical Sales Return Line"

    return_id = fields.Many2one("medical.sale.return", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", required=True)
    lot_id = fields.Many2one(
        "stock.lot", required=True, domain="[('product_id', '=', product_id)]"
    )
    quantity = fields.Float(required=True, default=1.0)
    product_uom_id = fields.Many2one(
        "uom.uom", related="product_id.uom_id", store=True, readonly=True
    )
    condition = fields.Selection(
        [
            ("sealed", "Sealed / Resalable"),
            ("opened", "Opened"),
            ("damaged", "Damaged"),
            ("temperature", "Temperature Excursion"),
            ("expired", "Expired"),
        ],
        required=True,
        default="sealed",
    )

    @api.constrains("quantity")
    def _check_positive_quantity(self):
        if any(line.quantity <= 0 for line in self):
            raise ValidationError(self.env._("Return quantity must be greater than zero."))
