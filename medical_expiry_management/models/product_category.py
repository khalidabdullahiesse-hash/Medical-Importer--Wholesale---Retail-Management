from odoo import api, fields, models


class ProductCategory(models.Model):
    _inherit = "product.category"

    is_medical_category = fields.Boolean(
        string="Medical / Pharmaceutical Category",
        default=False,
        help="Medical categories require lot/serial expiry tracking and use FEFO allocation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        fefo = self.env.ref("product_expiry.removal_fefo")
        for vals in vals_list:
            if vals.get("is_medical_category"):
                vals["removal_strategy_id"] = fefo.id
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("is_medical_category"):
            vals = dict(
                vals,
                removal_strategy_id=self.env.ref(
                    "product_expiry.removal_fefo"
                ).id,
            )
        return super().write(vals)
