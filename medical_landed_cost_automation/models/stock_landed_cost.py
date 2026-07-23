from odoo import _, fields, models


class StockLandedCost(models.Model):
    _inherit = "stock.landed.cost"

    medical_import_shipment_id = fields.Many2one(
        "medical.import.shipment", copy=False, index=True, ondelete="restrict"
    )

    def button_validate(self):
        result = super().button_validate()
        for cost in self.filtered("medical_import_shipment_id"):
            shipment = cost.medical_import_shipment_id
            shipment._medical_refresh_product_cost_sheet(cost)
            shipment.line_ids.product_id.product_tmpl_id.with_context(
                skip_medical_price_expiry=True,
                medical_cost_source=cost.display_name,
            ).write(
                {
                    "medical_cost_effective_date": cost.date,
                    "medical_cost_source": cost.display_name,
                }
            )
            shipment.message_post(
                body=_(
                    "Landed cost %(cost)s was posted. Inventory valuation and the per-product cost sheet are final.",
                    cost=cost.display_name,
                )
            )
        return result
