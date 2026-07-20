from odoo import fields, models
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    medical_sale_return_id = fields.Many2one(
        "medical.sale.return", string="Medical Sales Return", copy=False, tracking=True
    )

    def action_post(self):
        for move in self.filtered(lambda record: record.move_type == "out_refund"):
            medical_lines = move.invoice_line_ids.filtered(
                lambda line: line.product_id and line.product_id.is_storable
            )
            if medical_lines and (
                not move.medical_sale_return_id
                or move.medical_sale_return_id.state not in ("received", "credited")
            ):
                raise ValidationError(
                    self.env._(
                        "A received and approved medical Sales return is required before posting this credit note."
                    )
                )
        result = super().action_post()
        self.filtered(
            lambda move: move.move_type == "out_refund" and move.medical_sale_return_id
        ).mapped("medical_sale_return_id").write({"state": "credited"})
        return result
