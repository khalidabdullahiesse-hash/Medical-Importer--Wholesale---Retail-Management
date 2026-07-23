from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


APPROVAL_TYPES = [
    ("vendor_bill", "Vendor Bill"),
    ("outgoing_payment", "Outgoing Payment"),
    ("credit_note", "Customer Credit Note"),
    ("landed_cost", "Landed Cost"),
]


class GlobalHealFinanceApproval(models.Model):
    _name = "globalheal.finance.approval"
    _description = "GlobalHeal Finance Approval"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "request_date desc, id desc"

    name = fields.Char(default="New", readonly=True, copy=False, index=True)
    approval_type = fields.Selection(
        APPROVAL_TYPES, required=True, index=True, tracking=True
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
    is_current = fields.Boolean(default=True, required=True, index=True, copy=False)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    currency_id = fields.Many2one("res.currency", required=True)
    amount = fields.Monetary(currency_field="currency_id", required=True)
    reason = fields.Text(required=True, tracking=True)
    requested_by_id = fields.Many2one(
        "res.users", default=lambda self: self.env.user, required=True, readonly=True
    )
    request_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    approver_id = fields.Many2one("res.users", readonly=True, tracking=True)
    decision_date = fields.Datetime(readonly=True, tracking=True)
    decision_note = fields.Text(tracking=True)
    account_move_id = fields.Many2one(
        "account.move", ondelete="cascade", index=True
    )
    account_payment_id = fields.Many2one(
        "account.payment", ondelete="cascade", index=True
    )
    landed_cost_id = fields.Many2one(
        "stock.landed.cost", ondelete="cascade", index=True
    )
    requires_cfo = fields.Boolean(compute="_compute_requires_cfo", store=True)
    source_display_name = fields.Char(compute="_compute_source_display_name")

    @api.depends("amount", "company_id.globalheal_cfo_approval_threshold")
    def _compute_requires_cfo(self):
        for approval in self:
            threshold = approval.company_id.globalheal_cfo_approval_threshold
            approval.requires_cfo = bool(threshold and approval.amount >= threshold)

    @api.depends("account_move_id", "account_payment_id", "landed_cost_id")
    def _compute_source_display_name(self):
        for approval in self:
            source = approval._source_record()
            approval.source_display_name = source.display_name if source else False

    @api.constrains("account_move_id", "account_payment_id", "landed_cost_id")
    def _check_single_source(self):
        for approval in self:
            sources = [
                bool(approval.account_move_id),
                bool(approval.account_payment_id),
                bool(approval.landed_cost_id),
            ]
            if sum(sources) != 1:
                raise ValidationError(self.env._("A Finance approval must have exactly one source document."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "globalheal.finance.approval"
                ) or "New"
        return super().create(vals_list)

    def _source_record(self):
        self.ensure_one()
        return self.account_move_id or self.account_payment_id or self.landed_cost_id

    def _ensure_approver(self):
        if not self.env.user.has_group(
            "globalheal_finance_control.group_globalheal_finance_approver"
        ):
            raise AccessError(self.env._("Only a GlobalHeal Finance Approver can decide this request."))
        if self.requires_cfo and not self.env.user.has_group(
            "globalheal_finance_control.group_globalheal_finance_cfo"
        ):
            raise AccessError(self.env._("This amount requires a GlobalHeal CFO approver."))
        if self.requested_by_id == self.env.user:
            raise AccessError(self.env._("You cannot approve your own Finance request."))

    def action_approve(self):
        for approval in self:
            if approval.state != "pending" or not approval.is_current:
                raise ValidationError(self.env._("Only a current pending request can be approved."))
            approval._ensure_approver()
            approval.write(
                {
                    "state": "approved",
                    "approver_id": self.env.user.id,
                    "decision_date": fields.Datetime.now(),
                }
            )
            # The approver may not own the source application's edit group
            # (notably Inventory Administrator for landed costs). The decision
            # method is already group-, company-, threshold-, and maker-checker
            # protected, so elevate only the resulting state synchronization.
            approval._source_record().sudo()._globalheal_set_finance_approval_state(
                "approved"
            )
        return True

    def action_reject(self):
        for approval in self:
            if approval.state != "pending" or not approval.is_current:
                raise ValidationError(self.env._("Only a current pending request can be rejected."))
            approval._ensure_approver()
            approval.write(
                {
                    "state": "rejected",
                    "approver_id": self.env.user.id,
                    "decision_date": fields.Datetime.now(),
                }
            )
            approval._source_record().sudo()._globalheal_set_finance_approval_state(
                "rejected"
            )
        return True
