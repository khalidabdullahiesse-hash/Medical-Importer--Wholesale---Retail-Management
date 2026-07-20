from odoo import _, api, fields, models
from odoo.exceptions import UserError


class MedicalOperation(models.Model):
    _name = "medical.operation"
    _description = "Medical Operation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(required=True, default="New", copy=False, readonly=True)
    picking_id = fields.Many2one(
        "stock.picking",
        string="Receipt",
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
        "A receipt can have only one medical operation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get("name", "New") == "New":
                values["name"] = (
                    self.env["ir.sequence"].next_by_code("medical.operation.approval")
                    or "New"
                )
        operations = super().create(vals_list)
        for operation in operations:
            operation.picking_id.medical_operation_id = operation
            reviewer = operation.reviewer_id or operation.purchase_order_id.user_id
            if reviewer:
                operation.reviewer_id = reviewer
                operation.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=reviewer.id,
                    summary=_("Review paid medical import receipt"),
                )
        return operations

    def action_start_review(self):
        self.filtered(lambda operation: operation.state == "pending").write(
            {"state": "in_review", "reviewer_id": self.env.user.id}
        )

    def action_approve(self):
        """Unlock the standard receipt; stock moves only on receipt validation."""
        for operation in self:
            if operation.state not in ("pending", "in_review"):
                raise UserError(_("Only pending or in-review operations can be approved."))
            operation.write({"state": "approved", "reviewer_id": self.env.user.id})
            operation.activity_ids.action_done()
        return True

    def action_reject(self):
        for operation in self:
            if not operation.compliance_notes:
                raise UserError(_("Enter a rejection reason in Compliance Notes."))
            operation.write({"state": "rejected", "reviewer_id": self.env.user.id})
            operation.message_post(
                body=_("Medical operation rejected: %s", operation.compliance_notes)
            )
            operation.activity_ids.action_done()
        return True
