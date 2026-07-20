from odoo import _, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _create_import_shipments_for_newly_paid_bills(self, previous_states=None):
        """Create one shipment per PO when a vendor bill becomes paid."""
        paid_states = {"paid", "in_payment"}
        Shipment = self.env["medical.import.shipment"].sudo()

        for bill in self.filtered(
            lambda move: move.move_type == "in_invoice"
            and move.payment_state in paid_states
            and (
                previous_states is None
                or previous_states.get(move.id) not in paid_states
            )
        ):
            purchase_orders = bill.invoice_line_ids.purchase_line_id.order_id
            for purchase in purchase_orders:
                existing = Shipment.search(
                    [
                        "|",
                        ("purchase_id", "=", purchase.id),
                        ("purchase_order_ids", "in", [purchase.id]),
                    ],
                    limit=1,
                )
                if existing:
                    continue

                picking = purchase.picking_ids[:1]
                shipment = Shipment.create(
                    {
                        "supplier_id": purchase.partner_id.id,
                        "purchase_id": purchase.id,
                        "purchase_order_ids": [(4, purchase.id)],
                        "picking_id": picking.id,
                        "state": "draft",
                    }
                )
                purchase.sudo().message_post(
                    body=_(
                        "Import shipment %s was created automatically after "
                        "vendor bill %s was paid.",
                        shipment.display_name,
                        bill.display_name,
                    )
                )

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
