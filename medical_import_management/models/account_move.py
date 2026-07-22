from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _create_import_shipments_for_newly_paid_bills(self, previous_states=None):
        """Backfill shipments for legacy POs when a vendor bill becomes paid."""
        paid_states = {"paid", "in_payment"}

        for bill in self.filtered(
            lambda move: move.move_type == "in_invoice"
            and move.payment_state in paid_states
            and (
                previous_states is None
                or previous_states.get(move.id) not in paid_states
            )
        ):
            purchase_orders = bill.invoice_line_ids.purchase_line_id.order_id
            purchase_orders._ensure_import_shipments()

    def write(self, vals):
        previous_states = (
            {move.id: move.payment_state for move in self}
            if "payment_state" in vals
            else None
        )
        result = super().write(vals)
        if previous_states is not None:
            self._create_import_shipments_for_newly_paid_bills(previous_states)
        return result

    def _compute_payment_state(self):
        """Cover normal Odoo payments, where payment_state is recomputed, not written."""
        previous_states = {move.id: move.payment_state for move in self}
        super()._compute_payment_state()
        self._create_import_shipments_for_newly_paid_bills(previous_states)
