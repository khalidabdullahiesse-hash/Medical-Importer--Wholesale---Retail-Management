from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    medical_operation_id = fields.Many2one(
        "medical.operation", copy=False, readonly=True, ondelete="set null"
    )

    def button_validate(self):
        for picking in self:
            medical_import = picking.purchase_id.medical_import_id
            if picking.picking_type_code == "incoming" and medical_import:
                if not picking.medical_operation_id:
                    raise UserError(
                        _("This medical receipt is locked until the vendor bill is fully paid.")
                    )
                if picking.medical_operation_id.state != "approved":
                    raise UserError(
                        _("Approve the linked Medical Operation before receiving inventory.")
                    )
        return super().button_validate()

    def action_view_medical_operation(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Medical Operation"),
            "res_model": "medical.operation",
            "view_mode": "form",
            "res_id": self.medical_operation_id.id,
            "target": "current",
        }
