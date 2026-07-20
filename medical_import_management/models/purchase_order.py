from odoo import fields, models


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
