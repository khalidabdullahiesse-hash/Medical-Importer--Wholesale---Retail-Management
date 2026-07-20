from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    medical_operation_id = fields.Many2one(
        "medical.operation", copy=False, readonly=True, ondelete="set null"
    )

    def _medical_purchase_order(self):
        """Resolve the PO through chained push moves, including lazy transfers."""
        self.ensure_one()
        if self.purchase_id:
            return self.purchase_id
        moves = self.move_ids
        visited = self.env["stock.move"]
        while moves:
            order = (
                moves.purchase_line_id.order_id
                | moves.created_purchase_line_ids.order_id
            )[:1]
            if order:
                return order
            visited |= moves
            moves = moves.move_orig_ids - visited
        return self.env["purchase.order"]

    def _medical_import(self):
        self.ensure_one()
        return self._medical_purchase_order().medical_import_id

    def _get_medical_stock_transfer(self):
        """Return the chained Medical Operation -> Stock picking."""
        self.ensure_one()
        return self.move_ids.move_dest_ids.picking_id.filtered(
            lambda transfer: transfer.location_id.is_medical_operation_location
            and transfer.location_dest_id.usage == "internal"
        )[:1]

    def _get_upstream_medical_operation(self):
        """Find the review attached to the preceding routed picking."""
        self.ensure_one()
        moves = self.move_ids.move_orig_ids
        visited = self.env["stock.move"]
        while moves:
            operation = moves.picking_id.medical_operation_id[:1]
            if operation:
                return operation
            visited |= moves
            moves = moves.move_orig_ids - visited
        return self.env["medical.operation"]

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

    def button_validate(self):
        for picking in self:
            operation = picking._get_upstream_medical_operation()
            if operation and operation.state != "approved" and not picking.env.context.get(
                "medical_operation_approved"
            ):
                raise UserError(
                    _("Cannot move to Inventory: the Medical Operation is not approved.")
                )
        return super().button_validate()

    def _action_done(self):
        result = super()._action_done()
        for picking in self:
            medical_import = picking._medical_import()
            if not medical_import:
                continue

            # Lots and native expiry dates are already assigned on the routed move lines.
            lots = picking.move_line_ids.lot_id
            unlinked_lots = lots.filtered(lambda lot: not lot.medical_import_id)
            if unlinked_lots:
                unlinked_lots.write(
                    {"medical_import_id": medical_import.id, "compliance_status": "pending"}
                )

            # Input -> Medical Operation is now physically complete. Create the review
            # automatically and attach it to this shipment-stage transfer.
            if (
                picking.location_dest_id.is_medical_operation_location
                and not picking.medical_operation_id
            ):
                self.env["medical.operation"].create(
                    {
                        "name": "MO/%s" % picking.name,
                        "picking_id": picking.id,
                        "medical_import_id": medical_import.id,
                    }
                )
        return result
