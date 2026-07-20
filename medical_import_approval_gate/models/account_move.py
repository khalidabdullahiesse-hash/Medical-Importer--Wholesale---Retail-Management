from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _compute_payment_state(self):
        """Payment trigger: create one review gate for each open PO receipt."""
        result = super()._compute_payment_state()
        paid_bills = self.filtered(
            lambda move: move.move_type in ("in_invoice", "in_refund")
            and move.payment_state == "paid"
        )
        orders = paid_bills.invoice_line_ids.purchase_line_id.order_id.filtered(
            "medical_import_id"
        )
        for order in orders:
            receipts = order.picking_ids.filtered(
                lambda picking: picking.picking_type_code == "incoming"
                and picking.state not in ("done", "cancel")
            )
            for receipt in receipts.filtered(lambda picking: not picking.medical_operation_id):
                self.env["medical.operation"].create(
                    {
                        "picking_id": receipt.id,
                        "medical_import_id": order.medical_import_id.id,
                        "reviewer_id": order.user_id.id,
                    }
                )
        return result
