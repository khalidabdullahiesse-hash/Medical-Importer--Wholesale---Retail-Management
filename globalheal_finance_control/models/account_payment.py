from odoo import _, fields, models
from odoo.exceptions import ValidationError

from .account_move import FINANCE_APPROVAL_STATES


class AccountPayment(models.Model):
    _inherit = "account.payment"

    globalheal_finance_approval_state = fields.Selection(
        FINANCE_APPROVAL_STATES,
        default="not_required",
        required=True,
        tracking=True,
        copy=False,
    )
    globalheal_finance_request_reason = fields.Text(copy=False, tracking=True)
    globalheal_finance_approval_ids = fields.One2many(
        "globalheal.finance.approval", "account_payment_id", copy=False
    )
    globalheal_finance_approval_count = fields.Integer(
        compute="_compute_globalheal_finance_approval_count"
    )
    globalheal_source_move_line_ids = fields.Many2many(
        "account.move.line",
        "globalheal_payment_source_move_line_rel",
        "payment_id",
        "move_line_id",
        string="Source Payable Lines",
        copy=False,
        readonly=True,
    )

    def _compute_globalheal_finance_approval_count(self):
        for payment in self:
            payment.globalheal_finance_approval_count = len(
                payment.globalheal_finance_approval_ids
            )

    def _globalheal_finance_approval_required(self):
        self.ensure_one()
        threshold = self.company_id.globalheal_payment_approval_threshold
        return bool(
            self.payment_type == "outbound"
            and self.amount > 0
            and self.amount > threshold
        )

    def _globalheal_set_finance_approval_state(self, state):
        self.write({"globalheal_finance_approval_state": state})
        return True

    def action_submit_globalheal_finance_approval(self):
        approvals = self.env["globalheal.finance.approval"]
        for payment in self:
            if payment.state != "draft":
                raise ValidationError(_("Only a draft payment can be submitted."))
            if not payment._globalheal_finance_approval_required():
                payment.globalheal_finance_approval_state = "not_required"
                continue
            if not payment.globalheal_finance_request_reason:
                raise ValidationError(_("Enter a Finance approval reason before submitting."))
            payment.globalheal_finance_approval_ids.filtered("is_current").write(
                {"is_current": False, "state": "cancelled"}
            )
            approval = approvals.create(
                {
                    "approval_type": "outgoing_payment",
                    "account_payment_id": payment.id,
                    "company_id": payment.company_id.id,
                    "currency_id": payment.currency_id.id,
                    "amount": payment.amount,
                    "reason": payment.globalheal_finance_request_reason,
                }
            )
            payment.globalheal_finance_approval_state = "pending"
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
            "domain": [("account_payment_id", "=", self.id)],
            "context": {"default_account_payment_id": self.id},
        }

    def _globalheal_reconcile_source_lines(self):
        domain = [
            ("parent_state", "=", "posted"),
            ("account_type", "in", self._get_valid_payment_account_types()),
            ("reconciled", "=", False),
        ]
        for payment in self.filtered(lambda record: record.state == "in_process"):
            source_lines = payment.globalheal_source_move_line_ids.filtered(
                lambda line: not line.reconciled
            )
            payment_lines = payment.move_id.line_ids.filtered_domain(domain)
            for account in payment_lines.account_id:
                lines = (payment_lines + source_lines).filtered_domain(
                    [("account_id", "=", account.id), ("reconciled", "=", False)]
                )
                if lines:
                    lines.reconcile()
            if source_lines:
                source_lines.move_id.matched_payment_ids = [(4, payment.id)]

    def action_post(self):
        for payment in self:
            if (
                payment._globalheal_finance_approval_required()
                and payment.globalheal_finance_approval_state != "approved"
            ):
                raise ValidationError(
                    _("Finance approval is required before posting this outgoing payment.")
                )
        result = super().action_post()
        self._globalheal_reconcile_source_lines()
        return result

