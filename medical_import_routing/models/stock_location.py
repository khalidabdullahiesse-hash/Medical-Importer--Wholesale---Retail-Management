from odoo import fields, models


class StockLocation(models.Model):
    _inherit = "stock.location"

    is_medical_operation_location = fields.Boolean(
        string="Medical Operation Location",
        copy=False,
        help="Goods in this internal location are awaiting medical review.",
    )
