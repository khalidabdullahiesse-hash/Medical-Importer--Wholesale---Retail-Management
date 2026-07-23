from odoo import fields, models


PRICING_CHANNELS = [
    ("retail", "Retail"),
    ("pharmacy", "Pharmacy"),
    ("wholesale", "Wholesale"),
    ("institutional", "Institutional"),
    ("government", "Government / NGO"),
    ("short_expiry", "Short Expiry"),
]


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    medical_pricing_channel = fields.Selection(
        PRICING_CHANNELS,
        string="Medical Pricing Channel",
        index=True,
        help="Identifies the controlled sales channel served by this pricelist.",
    )
    medical_controlled = fields.Boolean(
        string="Controlled Medical Pricelist",
        default=False,
        index=True,
    )


class ProductPricelistItem(models.Model):
    _inherit = "product.pricelist.item"

    medical_contract_reference = fields.Char(string="Contract / Tender Reference")
    medical_approved_by_id = fields.Many2one("res.users", string="Approved By", readonly=True)
