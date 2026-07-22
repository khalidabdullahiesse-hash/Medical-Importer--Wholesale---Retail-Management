from odoo import _, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    medical_import_id = fields.Many2one(
        "medical.import",
        string="Medical Import",
        copy=False,
        index=True,
        ondelete="set null",
    )
    import_shipment_ids = fields.One2many(
        "medical.import.shipment",
        "purchase_order_id",
        string="Import Shipments",
    )

    def _ensure_import_shipments(self):
        """Create exactly one linked import shipment per confirmed PO."""
        Shipment = self.env["medical.import.shipment"].sudo()
        shipments = Shipment
        for purchase in self.filtered(lambda order: order.state in ("purchase", "done")):
            shipment = Shipment.search(
                [
                    "|",
                    ("purchase_id", "=", purchase.id),
                    ("purchase_order_ids", "in", [purchase.id]),
                ],
                limit=1,
            )
            if shipment:
                shipments |= shipment
                continue

            receipt = purchase.picking_ids.filtered(
                lambda picking: picking.picking_type_code == "incoming"
                and picking.state != "cancel"
            )[:1]
            shipment = Shipment.create(
                {
                    "supplier_id": purchase.partner_id.id,
                    "purchase_id": purchase.id,
                    "purchase_order_ids": [(4, purchase.id)],
                    "picking_id": receipt.id,
                    "state": "draft",
                }
            )
            shipments |= shipment
            purchase.sudo().message_post(
                body=_(
                    "Import shipment %s was created automatically when this "
                    "Purchase Order was confirmed.",
                    shipment.display_name,
                )
            )
        return shipments

    def button_confirm(self):
        result = super().button_confirm()
        self._ensure_import_shipments()
        return result
