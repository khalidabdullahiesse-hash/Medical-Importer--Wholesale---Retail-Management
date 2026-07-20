from odoo import fields, models
from odoo.exceptions import ValidationError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _sale_orders(self):
        return self.move_ids.sale_line_id.order_id

    def _check_medical_outgoing_lots(self):
        now = fields.Datetime.now()
        for picking in self.filtered(lambda record: record.picking_type_code == "outgoing"):
            orders = picking._sale_orders()
            for line in picking.move_line_ids.filtered("lot_id"):
                lot = line.lot_id
                if lot.quality_status != "released":
                    raise ValidationError(
                        self.env._("Batch %(batch)s is not released for sale.", batch=lot.display_name)
                    )
                if lot.expiration_date and lot.expiration_date <= now:
                    raise ValidationError(
                        self.env._("Expired batch %(batch)s cannot be delivered.", batch=lot.display_name)
                    )
                earlier_quants = self.env["stock.quant"].sudo().search(
                    [
                        ("product_id", "=", line.product_id.id),
                        ("location_id", "child_of", picking.location_id.id),
                        ("location_id.usage", "=", "internal"),
                        ("lot_id.quality_status", "=", "released"),
                        ("lot_id.expiration_date", ">", now),
                        ("lot_id.expiration_date", "<", lot.expiration_date),
                        ("quantity", ">", 0),
                    ]
                ).filtered(lambda quant: quant.quantity - quant.reserved_quantity > 0)
                if earlier_quants:
                    approved = orders.approval_ids.filtered(
                        lambda approval: approval.approval_type == "fefo_override"
                        and approval.state == "approved"
                    )
                    if not approved:
                        raise ValidationError(
                            self.env._(
                                "Batch %(batch)s is not the FEFO batch. Request and approve a FEFO override before delivery.",
                                batch=lot.display_name,
                            )
                        )

    def button_validate(self):
        self._check_medical_outgoing_lots()
        return super().button_validate()
