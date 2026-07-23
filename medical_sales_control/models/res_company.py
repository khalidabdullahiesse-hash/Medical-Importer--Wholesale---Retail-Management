from odoo import api, fields, models
from odoo.exceptions import ValidationError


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
    medical_default_cost_markup_percentage = fields.Float(
        string="Default Product Cost Markup (%)",
        default=0.0,
        help="Automatically assigned to new products. Changing it also fills products that do not yet have a markup.",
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
    medical_enforce_pricelist_channel = fields.Boolean(
        string="Enforce Customer Channel Pricelist",
        default=True,
    )
    medical_enforce_max_retail_price = fields.Boolean(
        string="Enforce Maximum Retail Price",
        default=True,
    )
    medical_retail_pricelist_id = fields.Many2one("product.pricelist", string="Retail Pricelist")
    medical_pharmacy_pricelist_id = fields.Many2one("product.pricelist", string="Pharmacy Pricelist")
    medical_wholesale_pricelist_id = fields.Many2one("product.pricelist", string="Wholesale Pricelist")
    medical_institutional_pricelist_id = fields.Many2one("product.pricelist", string="Institutional Pricelist")
    medical_government_pricelist_id = fields.Many2one("product.pricelist", string="Government / NGO Pricelist")
    medical_short_expiry_pricelist_id = fields.Many2one("product.pricelist", string="Short Expiry Pricelist")

    @api.constrains("medical_default_cost_markup_percentage")
    def _check_medical_default_cost_markup_percentage(self):
        for company in self:
            if company.medical_default_cost_markup_percentage < 0.0:
                raise ValidationError(self.env._("Default product cost markup cannot be negative."))

    def write(self, vals):
        result = super().write(vals)
        if "medical_default_cost_markup_percentage" in vals:
            for company in self:
                markup = company.medical_default_cost_markup_percentage
                if markup > 0.0:
                    products = self.env["product.template"].search(
                        [
                            ("company_id", "in", [False, company.id]),
                            ("medical_price_markup_percentage", "=", 0.0),
                        ]
                    )
                    products.write({"medical_price_markup_percentage": markup})
        return result

    def _medical_pricelist_field_for_channel(self, channel):
        return {
            "retail": "medical_retail_pricelist_id",
            "pharmacy": "medical_pharmacy_pricelist_id",
            "wholesale": "medical_wholesale_pricelist_id",
            "institutional": "medical_institutional_pricelist_id",
            "government": "medical_government_pricelist_id",
        }.get(channel)

    def _medical_pricelist_for_channel(self, channel):
        self.ensure_one()
        field_name = self._medical_pricelist_field_for_channel(channel)
        return field_name and self[field_name] or self.env["product.pricelist"]

    def action_generate_medical_pricelists(self):
        channel_fields = {
            "retail": ("Retail", "medical_retail_pricelist_id"),
            "pharmacy": ("Pharmacy", "medical_pharmacy_pricelist_id"),
            "wholesale": ("Wholesale", "medical_wholesale_pricelist_id"),
            "institutional": ("Institutional", "medical_institutional_pricelist_id"),
            "government": ("Government / NGO", "medical_government_pricelist_id"),
            "short_expiry": ("Short Expiry", "medical_short_expiry_pricelist_id"),
        }
        for company in self:
            updates = {}
            for channel, (label, field_name) in channel_fields.items():
                pricelist = company[field_name]
                if not pricelist:
                    pricelist = self.env["product.pricelist"].search(
                        [
                            ("company_id", "=", company.id),
                            ("medical_pricing_channel", "=", channel),
                        ],
                        limit=1,
                    )
                if not pricelist:
                    pricelist = self.env["product.pricelist"].create(
                        {
                            "name": self.env._("Medical %(channel)s", channel=label),
                            "currency_id": company.currency_id.id,
                            "company_id": company.id,
                            "medical_pricing_channel": channel,
                            "medical_controlled": True,
                        }
                    )
                updates[field_name] = pricelist.id
            company.write(updates)
        return True
