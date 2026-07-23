from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


class AccountMove(models.Model):
    _inherit = "account.move"

    medical_sale_return_id = fields.Many2one(
        "medical.sale.return", string="Medical Sales Return", copy=False, tracking=True
    )

    def _check_medical_credit_note_contents(self):
        for move in self.filtered(lambda record: record.move_type == "out_refund"):
            medical_lines = move.invoice_line_ids.filtered(
                lambda line: line.product_id and line.product_id.is_storable
            )
            if not medical_lines:
                continue
            sale_return = move.medical_sale_return_id
            if not sale_return or sale_return.state not in ("received", "credited"):
                raise ValidationError(
                    self.env._(
                        "A received and approved medical Sales return is required before posting this credit note."
                    )
                )
            original = sale_return.original_invoice_id
            if not original or original.state != "posted":
                raise ValidationError(
                    self.env._("The medical return must reference a posted original invoice.")
                )
            if move.partner_id.commercial_partner_id != original.partner_id.commercial_partner_id:
                raise ValidationError(
                    self.env._("The credit-note customer must match the original invoice customer.")
                )
            if move.reversed_entry_id and move.reversed_entry_id != original:
                raise ValidationError(
                    self.env._("The credit note must reverse the invoice linked to the medical return.")
                )

            returned_by_product = {}
            for line in sale_return.line_ids:
                returned_by_product[line.product_id] = (
                    returned_by_product.get(line.product_id, 0.0) + line.quantity
                )
            previously_credited = {}
            previous_moves = sale_return.credit_note_ids.filtered(
                lambda credit: credit.id != move.id and credit.state == "posted"
            )
            for line in previous_moves.invoice_line_ids.filtered(
                lambda item: item.product_id and item.product_id.is_storable
            ):
                previously_credited[line.product_id] = (
                    previously_credited.get(line.product_id, 0.0) + line.quantity
                )

            requested = {}
            original_lines = original.invoice_line_ids.filtered(
                lambda line: line.product_id and not line.display_type
            )
            for line in medical_lines:
                requested[line.product_id] = requested.get(line.product_id, 0.0) + line.quantity
                allowed = returned_by_product.get(line.product_id, 0.0) - previously_credited.get(
                    line.product_id, 0.0
                )
                if float_compare(
                    requested[line.product_id],
                    allowed,
                    precision_rounding=line.product_uom_id.rounding,
                ) > 0:
                    raise ValidationError(
                        self.env._(
                            "Credit quantity for %(product)s exceeds the approved, received, not-yet-credited return quantity.",
                            product=line.product_id.display_name,
                        )
                    )
                matching_original = original_lines.filtered(
                    lambda source: source.product_id == line.product_id
                    and float_compare(
                        source.price_unit,
                        line.price_unit,
                        precision_rounding=move.currency_id.rounding,
                    )
                    == 0
                    and float_compare(
                        source.discount,
                        line.discount,
                        precision_digits=2,
                    )
                    == 0
                    and set(source.tax_ids.ids) == set(line.tax_ids.ids)
                )
                if not matching_original:
                    raise ValidationError(
                        self.env._(
                            "Credit-note price, discount, and taxes for %s must match the original invoice.",
                            line.product_id.display_name,
                        )
                    )

    def action_post(self):
        self._check_medical_credit_note_contents()
        result = super().action_post()
        self.filtered(
            lambda move: move.move_type == "out_refund" and move.medical_sale_return_id
        ).mapped("medical_sale_return_id").write({"state": "credited"})
        return result
