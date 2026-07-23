from odoo import fields, models
from odoo.exceptions import AccessError, ValidationError


class MedicalSaleApproval(models.Model):
    _name = "medical.sale.approval"
    _description = "Medical Sales Approval"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "request_date desc, id desc"

    order_id = fields.Many2one(
        "sale.order", required=True, ondelete="cascade", index=True, tracking=True
    )
    return_id = fields.Many2one("medical.sale.return", ondelete="cascade", index=True)
    approval_type = fields.Selection(
        [
            ("discount", "Discount Override"),
            ("margin", "Low Margin"),
            ("credit", "Credit Override"),
            ("high_value", "High-value Sale"),
            ("short_expiry", "Short-expiry Sale"),
            ("price_floor", "Below Price Floor"),
            ("mrp_exception", "Maximum Retail Price Exception"),
            ("fefo_override", "FEFO Override"),
            ("blocked_customer", "Blocked Customer Release"),
            ("return", "Return"),
            ("credit_note", "Credit Note"),
        ],
        required=True,
        index=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("cancelled", "Cancelled"),
        ],
        default="pending",
        required=True,
        index=True,
        tracking=True,
    )
    is_current = fields.Boolean(
        string="Current Decision",
        default=True,
        required=True,
        index=True,
        copy=False,
        help="Only current order-level decisions determine the Sales order approval status.",
    )
    request_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    requested_by_id = fields.Many2one(
        "res.users", default=lambda self: self.env.user, readonly=True
    )
    reason = fields.Text(required=True)
    trigger_value = fields.Float(readonly=True)
    threshold_value = fields.Float(readonly=True)
    price_snapshot = fields.Monetary(
        string="Net Price Snapshot", currency_field="currency_id", readonly=True
    )
    cost_snapshot = fields.Monetary(
        string="Cost Snapshot", currency_field="currency_id", readonly=True
    )
    pricelist_snapshot = fields.Char(readonly=True)
    approver_id = fields.Many2one("res.users", readonly=True, tracking=True)
    decision_date = fields.Datetime(readonly=True, tracking=True)
    decision_note = fields.Text(tracking=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True)
    currency_id = fields.Many2one(related="order_id.currency_id", store=True)

    def _ensure_approver(self):
        if not self.env.user.has_group(
            "medical_sales_control.group_medical_sales_commercial_approver"
        ):
            raise AccessError(self.env._("Only a commercial approver can decide Sales approvals."))

    def action_approve(self):
        self._ensure_approver()
        for approval in self:
            if approval.state != "pending":
                raise ValidationError(self.env._("Only pending approvals can be approved."))
            approval.write(
                {
                    "state": "approved",
                    "approver_id": self.env.user.id,
                    "decision_date": fields.Datetime.now(),
                }
            )
            approval.order_id._refresh_commercial_approval_state()
        return True

    def action_reject(self):
        self._ensure_approver()
        for approval in self:
            if approval.state != "pending":
                raise ValidationError(self.env._("Only pending approvals can be rejected."))
            approval.write(
                {
                    "state": "rejected",
                    "approver_id": self.env.user.id,
                    "decision_date": fields.Datetime.now(),
                }
            )
            approval.order_id._refresh_commercial_approval_state()
        return True
