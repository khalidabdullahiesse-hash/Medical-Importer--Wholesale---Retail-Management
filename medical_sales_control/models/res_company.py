from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    medical_max_sales_discount = fields.Float(
        string="Maximum Sales Discount (%)",
        default=10.0,
    )
    medical_minimum_sale_margin = fields.Float(
        string="Minimum Sales Margin (%)",
        default=15.0,
    )
    medical_high_value_sale_amount = fields.Monetary(
        string="High-value Sale Threshold",
        default=100000.0,
        currency_field="currency_id",
    )
    medical_short_expiry_days = fields.Integer(
        string="Short-expiry Sale Threshold (Days)",
        default=90,
    )
