from odoo import _, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def action_create_payments(self):
        vendor_bills = self.line_ids.move_id.filtered(
            lambda move: move.move_type == "in_invoice"
        )
        result = super().action_create_payments()

        if not vendor_bills:
            return result

        # Payment state is normally recomputed by reconciliation rather than
        # written directly. Recheck here so the payment wizard consistently
        # creates the shipment before building its redirect action.
        vendor_bills._create_import_shipments_for_newly_paid_bills()

        purchase_orders = vendor_bills.invoice_line_ids.purchase_line_id.order_id
        shipments = self.env["medical.import.shipment"].search(
            [("purchase_id", "in", purchase_orders.ids)]
        )
        if not shipments:
            return result

        action = self.env.ref(
            "medical_base.action_medical_import_shipments"
        ).sudo().read()[0]
        if len(shipments) == 1:
            action.update(
                {
                    "name": _("Import Shipment"),
                    "view_mode": "form",
                    "views": [(False, "form")],
                    "res_id": shipments.id,
                    "target": "current",
                }
            )
            action.pop("domain", None)
        else:
            action.update(
                {
                    "view_mode": "list,form",
                    "views": [(False, "list"), (False, "form")],
                    "domain": [("id", "in", shipments.ids)],
                    "target": "current",
                }
            )
            action.pop("res_id", None)
        return action
