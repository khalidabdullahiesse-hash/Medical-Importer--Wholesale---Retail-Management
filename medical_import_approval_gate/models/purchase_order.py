from odoo import _, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    medical_operation_count = fields.Integer(compute="_compute_medical_operation_count")

    def _compute_medical_operation_count(self):
        for order in self:
            order.medical_operation_count = self.env["medical.operation"].search_count(
                [("purchase_order_id", "=", order.id)]
            )

    def action_view_medical_operations(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Medical Operations"),
            "res_model": "medical.operation",
            "view_mode": "list,kanban,form",
            "domain": [("purchase_order_id", "=", self.id)],
            "context": {"default_medical_import_id": self.medical_import_id.id},
        }
