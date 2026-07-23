from odoo import _, fields, models
from odoo.exceptions import ValidationError


FINANCE_APPROVAL_STATES = [
    ("not_required", "Not Required"),
    ("required", "Required"),
    ("pending", "Pending Approval"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("expired", "Expired"),
]


class AccountMove(models.Model):
    _inherit = "account.move"

    globalheal_finance_approval_state = fields.Selection(
        FINANCE_APPROVAL_STATES,
        default="not_required",
        required=True,
        tracking=True,
        copy=False,
    )
    globalheal_finance_request_reason = fields.Text(copy=False, tracking=True)
    globalheal_finance_approval_ids = fields.One2many(
        "globalheal.finance.approval", "account_move_id", copy=False
    )
    globalheal_finance_approval_count = fields.Integer(
        compute="_compute_globalheal_finance_approval_count"
    )

    def _compute_globalheal_finance_approval_count(self):
        for move in self:
            move.globalheal_finance_approval_count = len(
                move.globalheal_finance_approval_ids
            )

    def _globalheal_finance_approval_type(self):
        self.ensure_one()
        if self.move_type == "in_invoice":
            return "vendor_bill"
        if self.move_type == "out_refund":
            return "credit_note"
        return False

    def _globalheal_finance_approval_threshold(self):
        self.ensure_one()
        if self.move_type == "in_invoice":
            return self.company_id.globalheal_vendor_bill_approval_threshold
        if self.move_type == "out_refund":
            return self.company_id.globalheal_credit_note_approval_threshold
        return 0.0

    def _globalheal_finance_approval_required(self):
        self.ensure_one()
        approval_type = self._globalheal_finance_approval_type()
        if not approval_type or self.amount_total <= 0:
            return False
        return self.amount_total > self._globalheal_finance_approval_threshold()

    def _globalheal_set_finance_approval_state(self, state):
        self.write({"globalheal_finance_approval_state": state})
        return True

    def _globalheal_expire_finance_approval(self):
        for move in self.filtered(
            lambda record: record.state == "draft"
            and record.globalheal_finance_approval_state in ("pending", "approved")
        ):
            move.globalheal_finance_approval_ids.filtered("is_current").write(
                {"is_current": False, "state": "cancelled"}
            )
            move.with_context(skip_globalheal_finance_expiry=True).write(
                {"globalheal_finance_approval_state": "expired"}
            )

    def action_submit_globalheal_finance_approval(self):
        approvals = self.env["globalheal.finance.approval"]
        for move in self:
            if move.state != "draft":
                raise ValidationError(_("Only a draft accounting document can be submitted."))
            approval_type = move._globalheal_finance_approval_type()
            if not approval_type or not move._globalheal_finance_approval_required():
                move.globalheal_finance_approval_state = "not_required"
                continue
            if not move.globalheal_finance_request_reason:
                raise ValidationError(_("Enter a Finance approval reason before submitting."))
            move.globalheal_finance_approval_ids.filtered("is_current").write(
                {"is_current": False, "state": "cancelled"}
            )
            approval = approvals.create(
                {
                    "approval_type": approval_type,
                    "account_move_id": move.id,
                    "company_id": move.company_id.id,
                    "currency_id": move.currency_id.id,
                    "amount": move.amount_total,
                    "reason": move.globalheal_finance_request_reason,
                }
            )
            move.globalheal_finance_approval_state = "pending"
            approvals |= approval
        if len(approvals) == 1:
            return {
                "type": "ir.actions.act_window",
                "name": _("Finance Approval"),
                "res_model": "globalheal.finance.approval",
                "res_id": approvals.id,
                "view_mode": "form",
                "target": "current",
            }
        return True

    def action_view_globalheal_finance_approvals(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Finance Approvals"),
            "res_model": "globalheal.finance.approval",
            "view_mode": "list,form",
            "domain": [("account_move_id", "=", self.id)],
            "context": {"default_account_move_id": self.id},
        }

    def action_post(self):
        for move in self:
            if (
                move._globalheal_finance_approval_required()
                and move.globalheal_finance_approval_state != "approved"
            ):
                label = dict(move._fields["move_type"].selection).get(
                    move.move_type, move.move_type
                )
                raise ValidationError(
                    _("Finance approval is required before posting this %s.", label)
                )
        return super().action_post()

    def write(self, vals):
        sensitive = {
            "partner_id",
            "currency_id",
            "journal_id",
            "invoice_date",
            "invoice_date_due",
            "invoice_line_ids",
        }
        expire = bool(sensitive.intersection(vals)) and not self.env.context.get(
            "skip_globalheal_finance_expiry"
        )
        result = super().write(vals)
        if expire:
            self._globalheal_expire_finance_approval()
        return result

