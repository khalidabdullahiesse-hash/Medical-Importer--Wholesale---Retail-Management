from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    medical_max_sales_discount = fields.Float(
        related="company_id.medical_max_sales_discount",
        readonly=False,
    )
    medical_minimum_sale_margin = fields.Float(
        related="company_id.medical_minimum_sale_margin",
        readonly=False,
    )
    medical_high_value_sale_amount = fields.Monetary(
        related="company_id.medical_high_value_sale_amount",
        readonly=False,
    )
    medical_short_expiry_days = fields.Integer(
        related="company_id.medical_short_expiry_days",
        readonly=False,
    )
