from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class MedicalOperation(models.Model):
    _name = "medical.operation"
    _description = "Medical Operation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(required=True, default="New", copy=False, readonly=True)
    picking_id = fields.Many2one(
        "stock.picking",
        string="Shipment to Medical Operation",
        required=True,
        copy=False,
        ondelete="restrict",
        tracking=True,
    )
    medical_import_id = fields.Many2one(
        "medical.import",
        required=True,
        copy=False,
        ondelete="restrict",
        tracking=True,
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        related="medical_import_id.purchase_order_id",
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("in_review", "In Review"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        default="pending",
        required=True,
        copy=False,
        tracking=True,
        index=True,
    )
    compliance_notes = fields.Text(tracking=True)
    reviewer_id = fields.Many2one("res.users", copy=False, tracking=True)

    _picking_unique = models.Constraint(
        "UNIQUE(picking_id)",
        "A stock transfer can have only one medical operation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get("name", "New") == "New":
                values["name"] = (
                    self.env["ir.sequence"].next_by_code("medical.operation.routing")
                    or "New"
                )
        operations = super().create(vals_list)
        for operation in operations:
            operation.picking_id.medical_operation_id = operation
        return operations

    def action_start_review(self):
        self.filtered(lambda operation: operation.state == "pending").write(
            {"state": "in_review", "reviewer_id": self.env.user.id}
        )

    def action_approve(self):
        """Approve review, then validate Medical Operation -> Stock."""
        if not (
            self.env.user.has_group("medical_import_routing.group_medical_compliance_reviewer")
            or self.env.user.has_group("stock.group_stock_manager")
        ):
            raise AccessError(_("Only Medical Compliance Reviewers can approve operations."))
        for operation in self:
            if operation.state not in ("pending", "in_review"):
                raise UserError(_("Only pending or in-review operations can be approved."))
            operation.write({"state": "approved", "reviewer_id": self.env.user.id})
            lots = operation.picking_id.move_line_ids.lot_id
            lots.write({"compliance_status": "approved"})
            lots.action_release()
            next_picking = operation.picking_id._get_medical_stock_transfer()
            if not next_picking:
                raise UserError(_("The Medical Operation to Stock transfer was not found."))
            if next_picking.state not in ("done", "cancel"):
                next_picking.action_assign()
                next_picking.with_context(medical_operation_approved=True).button_validate()
        return True

    def action_reject(self):
        if not (
            self.env.user.has_group("medical_import_routing.group_medical_compliance_reviewer")
            or self.env.user.has_group("stock.group_stock_manager")
        ):
            raise AccessError(_("Only Medical Compliance Reviewers can reject operations."))
        for operation in self:
            if not operation.compliance_notes:
                raise UserError(_("Enter a rejection reason in Compliance Notes."))
            operation.write({"state": "rejected", "reviewer_id": self.env.user.id})
            lots = operation.picking_id.move_line_ids.lot_id
            lots.write({"compliance_status": "rejected"})
            lots.action_reject()
            operation.message_post(
                body=_("Medical operation rejected: %s", operation.compliance_notes)
            )
        return True
