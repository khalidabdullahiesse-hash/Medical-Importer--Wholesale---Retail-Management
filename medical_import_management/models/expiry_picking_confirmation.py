from odoo import models


class ExpiryPickingConfirmation(models.TransientModel):
    _inherit = "expiry.picking.confirmation"

    def _close_confirmed_import_shipments(self):
        shipment_ids = self.env.context.get("medical_import_shipment_ids", [])
        if shipment_ids:
            self.env["medical.import.shipment"].browse(
                shipment_ids
            )._mark_closed_after_receipt()

    def process(self):
        result = super().process()
        self._close_confirmed_import_shipments()
        return result

    def process_no_expired(self):
        result = super().process_no_expired()
        self._close_confirmed_import_shipments()
        return result
