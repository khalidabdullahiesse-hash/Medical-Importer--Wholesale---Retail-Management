from odoo import _, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        """Keep medical receipts pending until the shipment is closed.

        Odoo creates the incoming picking when the purchase order is confirmed.
        That picking must remain pending so a user cannot post the products to
        stock from Inventory before the import shipment finishes its stages.
        ``action_close_shipment`` supplies the private context key below when it
        validates the same picking at the released stage.
        """
        if not self.env.context.get("medical_import_shipment_close"):
            Shipment = self.env["medical.import.shipment"]
            for picking in self.filtered(
                lambda record: record.picking_type_code == "incoming"
                and record.state not in ("done", "cancel")
            ):
                shipment = Shipment.search(
                    [("picking_id", "=", picking.id)], limit=1
                )
                if shipment:
                    raise UserError(
                        _(
                            "Receipt %(receipt)s is controlled by import shipment "
                            "%(shipment)s. Complete the shipment stages, then use "
                            "Close on the shipment to receive the products into "
                            "Inventory.",
                            receipt=picking.display_name,
                            shipment=shipment.display_name,
                        )
                    )
                if picking.purchase_id.medical_import_id:
                    raise UserError(
                        _(
                            "This medical receipt is locked until the vendor bill "
                            "is paid and its import shipment is created."
                        )
                    )
        return super().button_validate()

    def _action_done(self):
        """Link received lots to the medical import behind the purchase order."""
        result = super()._action_done()
        for picking in self.filtered(
            lambda record: record.picking_type_code == "incoming"
            and record.purchase_id.medical_import_id
        ):
            medical_import = picking.purchase_id.medical_import_id
            lots = picking.move_line_ids.lot_id.filtered(
                lambda lot: not lot.medical_import_id
            )
            if lots:
                lots.write(
                    {
                        "medical_import_id": medical_import.id,
                        "compliance_status": "pending",
                    }
                )
            if medical_import.state != "received":
                medical_import.state = "received"
        return result
