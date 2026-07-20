from odoo import fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    medical_import_id = fields.Many2one(
        "medical.import",
        string="Medical Import",
        copy=False,
        index=True,
        ondelete="set null",
    )
    compliance_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        string="Compliance Status",
        default="pending",
        required=True,
        copy=False,
        index=True,
    )
