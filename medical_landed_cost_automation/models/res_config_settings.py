from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    medical_auto_create_shipment_landed_cost = fields.Boolean(
        related="company_id.medical_auto_create_shipment_landed_cost",
        readonly=False,
    )
