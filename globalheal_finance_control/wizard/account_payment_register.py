from odoo import _, fields, models
from odoo.exceptions import ValidationError


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    globalheal_finance_request_reason = fields.Text(
        string="Finance Approval Reason",
        help="Required when an outgoing payment exceeds the company approval threshold.",
    )

    def _globalheal_requires_approval(self):
        self.ensure_one()
        threshold = self.company_id.globalheal_payment_approval_threshold
        return bool(
            self.payment_type == "outbound" and self.amount > 0 and self.amount > threshold
        )

    def action_create_payments(self):
        if self._globalheal_requires_approval() and not self.globalheal_finance_request_reason:
            raise ValidationError(
                _("Enter a Finance approval reason for this outgoing payment.")
            )
        return super().action_create_payments()

    def _init_payments(self, to_process, edit_mode=False):
        payments = super()._init_payments(to_process, edit_mode=edit_mode)
        for payment, vals in zip(payments, to_process):
            values = {
                "globalheal_finance_request_reason": self.globalheal_finance_request_reason,
                "globalheal_source_move_line_ids": [(6, 0, vals["to_reconcile"].ids)],
            }
            # Odoo 19 may compute a newly initialized register payment as
            # ``in_process`` as soon as its journal entry exists. An approval-
            # controlled payment must remain unposted until the independent
            # approver releases it.
            if payment._globalheal_finance_approval_required():
                values["state"] = "draft"
            payment.write(values)
            if payment._globalheal_finance_approval_required():
                payment.action_submit_globalheal_finance_approval()
        return payments

    def _post_payments(self, to_process, edit_mode=False):
        ready = [
            vals
            for vals in to_process
            if not vals["payment"]._globalheal_finance_approval_required()
            or vals["payment"].globalheal_finance_approval_state == "approved"
        ]
        if ready:
            return super(AccountPaymentRegister, self)._post_payments(
                ready, edit_mode=edit_mode
            )
        return True

    def _reconcile_payments(self, to_process, edit_mode=False):
        posted = [vals for vals in to_process if vals["payment"].state == "in_process"]
        if posted:
            return super(AccountPaymentRegister, self)._reconcile_payments(
                posted, edit_mode=edit_mode
            )
        return True
