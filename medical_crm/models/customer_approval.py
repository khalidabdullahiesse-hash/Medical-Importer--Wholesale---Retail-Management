from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


APPROVAL_OPEN_STATES = (
    "sales_review",
    "compliance_review",
    "finance_review",
    "executive_review",
)


class MedicalCustomerApproval(models.Model):
    _name = "medical.customer.approval"
    _description = "Medical Customer Approval"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(
        default="New",
        required=True,
        readonly=True,
        copy=False,
        index=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        required=True,
        ondelete="restrict",
        tracking=True,
        index=True,
        check_company=True,
    )
    lead_id = fields.Many2one(
        "crm.lead",
        string="Source Opportunity",
        ondelete="set null",
        tracking=True,
        check_company=True,
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    state = fields.Selection(
        [
            ("sales_review", "Sales Review"),
            ("compliance_review", "Compliance Review"),
            ("finance_review", "Finance Review"),
            ("executive_review", "Executive Review"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("cancelled", "Cancelled"),
            ("superseded", "Superseded"),
        ],
        default="sales_review",
        required=True,
        tracking=True,
        index=True,
        copy=False,
    )
    is_current = fields.Boolean(default=True, required=True, index=True, copy=False)
    submission_reason = fields.Text(required=True, tracking=True)
    submitted_by_id = fields.Many2one(
        "res.users",
        default=lambda self: self.env.user,
        required=True,
        readonly=True,
        copy=False,
    )
    submitted_date = fields.Datetime(
        default=fields.Datetime.now,
        required=True,
        readonly=True,
        copy=False,
    )
    requested_credit_limit = fields.Monetary(
        currency_field="currency_id",
        tracking=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="partner_id.currency_id",
        readonly=True,
    )
    requested_payment_term_id = fields.Many2one(
        "account.payment.term",
        string="Requested Payment Terms",
        tracking=True,
    )
    requested_pricelist_id = fields.Many2one(
        "product.pricelist",
        string="Requested Price List",
        tracking=True,
    )
    requested_risk_category = fields.Selection(
        [("low", "Low"), ("medium", "Medium"), ("high", "High")],
        required=True,
        default="medium",
        tracking=True,
    )
    sales_approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    sales_approved_date = fields.Datetime(readonly=True, copy=False)
    compliance_approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    compliance_approved_date = fields.Datetime(readonly=True, copy=False)
    finance_approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    finance_approved_date = fields.Datetime(readonly=True, copy=False)
    executive_approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    executive_approved_date = fields.Datetime(readonly=True, copy=False)
    decided_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    decision_date = fields.Datetime(readonly=True, copy=False)
    decision_note = fields.Text(tracking=True, copy=False)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "medical_customer_approval_attachment_rel",
        "approval_id",
        "attachment_id",
        string="Supporting Documents",
    )
    requires_executive_approval = fields.Boolean(
        compute="_compute_requires_executive_approval",
        store=True,
    )

    @api.depends("requested_risk_category")
    def _compute_requires_executive_approval(self):
        for approval in self:
            approval.requires_executive_approval = (
                approval.requested_risk_category == "high"
            )

    @api.model
    def _required_group_by_state(self):
        return {
            "sales_review": (
                "medical_crm.group_medical_crm_sales_manager",
                "Medical CRM Sales Manager",
            ),
            "compliance_review": (
                "medical_crm.group_medical_crm_compliance_reviewer",
                "Medical CRM Compliance Reviewer",
            ),
            "finance_review": (
                "medical_crm.group_medical_crm_finance_approver",
                "Medical CRM Finance Approver",
            ),
            "executive_review": (
                "medical_crm.group_medical_crm_executive_approver",
                "Medical CRM Executive Approver",
            ),
        }

    def _check_reviewer(self, expected_state):
        self.ensure_one()
        if self.state != expected_state:
            raise ValidationError(
                self.env._("This approval is not waiting for %(stage)s.", stage=expected_state)
            )
        xmlid, label = self._required_group_by_state()[expected_state]
        if not self.env.user.has_group(xmlid):
            raise AccessError(self.env._("Only a %(role)s can perform this review.", role=label))

    def action_sales_approve(self):
        for approval in self:
            approval._check_reviewer("sales_review")
            approval.write(
                {
                    "state": "compliance_review",
                    "sales_approved_by_id": self.env.user.id,
                    "sales_approved_date": fields.Datetime.now(),
                }
            )
        return True

    def action_compliance_approve(self):
        for approval in self:
            approval._check_reviewer("compliance_review")
            approval.partner_id._validate_medical_customer_onboarding()
            approval.write(
                {
                    "state": "finance_review",
                    "compliance_approved_by_id": self.env.user.id,
                    "compliance_approved_date": fields.Datetime.now(),
                }
            )
        return True

    def action_finance_approve(self):
        for approval in self:
            approval._check_reviewer("finance_review")
            values = {
                "finance_approved_by_id": self.env.user.id,
                "finance_approved_date": fields.Datetime.now(),
            }
            if approval.requires_executive_approval:
                values["state"] = "executive_review"
                approval.write(values)
            else:
                approval.write(values)
                approval._complete_approval()
        return True

    def action_executive_approve(self):
        for approval in self:
            approval._check_reviewer("executive_review")
            approval.write(
                {
                    "executive_approved_by_id": self.env.user.id,
                    "executive_approved_date": fields.Datetime.now(),
                }
            )
            approval._complete_approval()
        return True

    def _complete_approval(self):
        self.ensure_one()
        if self.state not in ("finance_review", "executive_review"):
            raise ValidationError(self.env._("This customer approval cannot be completed."))
        self.partner_id._finalize_medical_customer_approval(self)
        self.write(
            {
                "state": "approved",
                "decided_by_id": self.env.user.id,
                "decision_date": fields.Datetime.now(),
            }
        )
        self.message_post(body=self.env._("Customer onboarding approved and activated."))

    def action_reject(self):
        for approval in self:
            if approval.state not in APPROVAL_OPEN_STATES:
                raise ValidationError(self.env._("Only an open approval can be rejected."))
            approval._check_reviewer(approval.state)
            note = approval.decision_note or approval.partner_id.commercial_block_reason
            if not note:
                raise ValidationError(self.env._("Enter a rejection reason before rejecting."))
            approval.write(
                {
                    "state": "rejected",
                    "decision_note": note,
                    "decided_by_id": self.env.user.id,
                    "decision_date": fields.Datetime.now(),
                }
            )
            approval.partner_id.with_context(skip_medical_crm_reapproval=True).write(
                {
                    "commercial_status": "rejected",
                    "commercial_block_reason": note,
                }
            )
            approval.message_post(body=self.env._("Customer onboarding rejected: %s", note))
        return True

    def action_cancel(self):
        for approval in self:
            if approval.state not in APPROVAL_OPEN_STATES:
                raise ValidationError(self.env._("Only an open approval can be cancelled."))
            if not self.env.user.has_group("medical_crm.group_medical_crm_sales_manager"):
                raise AccessError(self.env._("Only a Sales Manager can cancel an approval."))
            approval.write({"state": "cancelled", "is_current": False})
            approval.partner_id.with_context(skip_medical_crm_reapproval=True).write(
                {"commercial_status": "draft"}
            )
        return True

    @api.model
    def _approval_action(self, approval):
        return {
            "type": "ir.actions.act_window",
            "name": "Customer Approval",
            "res_model": "medical.customer.approval",
            "res_id": approval.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get("name", "New") == "New":
                values["name"] = self.env["ir.sequence"].next_by_code(
                    "medical.customer.approval"
                ) or "New"
        return super().create(vals_list)
