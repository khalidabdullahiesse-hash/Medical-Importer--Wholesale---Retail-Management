from odoo import _, fields, models
from odoo.exceptions import UserError


class MedicalImport(models.Model):
    _name = "medical.import"
    _description = "Medical Import"
    _order = "id desc"

    name = fields.Char(required=True, index=True)
    supplier_id = fields.Many2one(
        "res.partner",
        string="Supplier",
        domain="[('supplier_rank', '>', 0)]",
        ondelete="restrict",
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Purchase Order",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("ordered", "Ordered"),
            ("received", "Received"),
        ],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
        index=True,
    )

    def action_create_purchase_order(self):
        """Create and open the standard purchase order for this import."""
        self.ensure_one()
        if self.purchase_order_id:
            return self.action_view_purchase_order()
        if not self.supplier_id:
            raise UserError(_("Select a supplier before creating a purchase order."))

        purchase_order = self.env["purchase.order"].create(
            {
                "partner_id": self.supplier_id.id,
                "origin": self.name,
                "medical_import_id": self.id,
            }
        )
        self.write(
            {
                "purchase_order_id": purchase_order.id,
                "state": "ordered",
            }
        )
        return self.action_view_purchase_order()

    def action_view_purchase_order(self):
        self.ensure_one()
        if not self.purchase_order_id:
            raise UserError(_("No purchase order is linked to this import."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Purchase Order"),
            "res_model": "purchase.order",
            "view_mode": "form",
            "res_id": self.purchase_order_id.id,
            "target": "current",
        }
