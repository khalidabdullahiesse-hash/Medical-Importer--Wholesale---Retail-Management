from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    medical_auto_create_shipment_landed_cost = fields.Boolean(
        string="Automatically Calculate Import Landed Cost",
        default=True,
        help="Create and calculate a draft landed-cost document when an import shipment receipt is closed.",
    )
