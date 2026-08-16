from collections import Counter

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MedicalImportShipmentLine(models.Model):
    _inherit = "medical.import.shipment.line"

    # PO-created shipment lines do not yet have batch compliance details. These
    # existing fields remain available and can be completed during the workflow.
    batch_number = fields.Char(required=False)
    expiry_date = fields.Date(required=False)
    unit_price = fields.Monetary(currency_field="currency_id")

    @api.constrains("manufacturing_date", "expiry_date")
    def _check_medical_date_order(self):
        for line in self:
            if not line.manufacturing_date or not line.expiry_date:
                continue
            if line.expiry_date < line.manufacturing_date:
                raise ValidationError(
                    _(
                        "Expiry Date %(expiry)s for %(product)s, batch %(batch)s "
                        "cannot be before Manufacturing Date %(manufacturing)s.",
                        expiry=line.expiry_date,
                        product=line.product_id.display_name,
                        batch=line.batch_number or _("(not entered)"),
                        manufacturing=line.manufacturing_date,
                    )
                )

    @api.constrains("product_id", "quantity", "shipment_id")
    def _check_purchase_order_lines(self):
        if self.env.context.get("skip_po_line_match"):
            return
        for shipment in self.shipment_id:
            purchase = shipment.purchase_order_id
            if not purchase or shipment.is_manual_override:
                continue
            purchase_lines = Counter(
                (line.product_id.id, line.product_qty)
                for line in purchase.order_line
                if not line.display_type
            )
            shipment_lines = Counter(
                (line.product_id.id, line.quantity) for line in shipment.line_ids
            )
            if shipment_lines != purchase_lines:
                raise ValidationError(
                    _(
                        "Shipment products and quantities must match Purchase Order %s. "
                        "Enable Override PO Lines to edit them manually.",
                        purchase.display_name,
                    )
                )

    def unlink(self):
        shipments = self.shipment_id
        result = super().unlink()
        for shipment in shipments:
            if (
                shipment.purchase_order_id
                and not shipment.is_manual_override
                and not shipment.line_ids
            ):
                raise ValidationError(
                    _(
                        "Shipment products and quantities must match Purchase Order %s. "
                        "Enable Override PO Lines to edit them manually.",
                        shipment.purchase_order_id.display_name,
                    )
                )
            shipment.line_ids._check_purchase_order_lines()
        return result
