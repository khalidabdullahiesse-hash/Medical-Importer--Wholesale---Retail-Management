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
    medical_default_cost_markup_percentage = fields.Float(
        related="company_id.medical_default_cost_markup_percentage",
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
    medical_enforce_pricelist_channel = fields.Boolean(
        related="company_id.medical_enforce_pricelist_channel", readonly=False
    )
    medical_enforce_max_retail_price = fields.Boolean(
        related="company_id.medical_enforce_max_retail_price", readonly=False
    )
    medical_retail_pricelist_id = fields.Many2one(
        related="company_id.medical_retail_pricelist_id", readonly=False
    )
    medical_pharmacy_pricelist_id = fields.Many2one(
        related="company_id.medical_pharmacy_pricelist_id", readonly=False
    )
    medical_wholesale_pricelist_id = fields.Many2one(
        related="company_id.medical_wholesale_pricelist_id", readonly=False
    )
    medical_institutional_pricelist_id = fields.Many2one(
        related="company_id.medical_institutional_pricelist_id", readonly=False
    )
    medical_government_pricelist_id = fields.Many2one(
        related="company_id.medical_government_pricelist_id", readonly=False
    )
    medical_short_expiry_pricelist_id = fields.Many2one(
        related="company_id.medical_short_expiry_pricelist_id", readonly=False
    )

    def action_generate_medical_pricelists(self):
        self.company_id.action_generate_medical_pricelists()
        return {"type": "ir.actions.client", "tag": "reload"}
