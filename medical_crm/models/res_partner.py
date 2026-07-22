from odoo import api, fields, models
from odoo.exceptions import ValidationError


CONTROLLED_CUSTOMER_FIELDS = {
    "medical_partner_type",
    "territory_id",
    "tax_identification_number",
    "vat",
    "customer_license_type",
    "customer_license_number",
    "customer_license_expiry",
    "property_payment_term_id",
    "property_product_pricelist",
    "payment_credit_limit",
    "commercial_risk_category",
}


class ResPartner(models.Model):
    _inherit = "res.partner"

    medical_partner_type = fields.Selection(
        selection_add=[
            ("clinic", "Clinic"),
            ("drug_store", "Drug Store"),
            ("institutional", "Institutional Buyer"),
        ],
        ondelete={
            "clinic": "set null",
            "drug_store": "set null",
            "institutional": "set null",
        },
    )
    customer_code = fields.Char(index=True, tracking=True, copy=False)
    trade_name = fields.Char(index=True, tracking=True)
    sub_city = fields.Char(index=True, tracking=True)
    territory_id = fields.Many2one(
        "medical.sales.territory",
        string="Territory Assignment",
        tracking=True,
        check_company=True,
    )
    customer_license_type = fields.Selection(
        [
            ("health_facility", "Health Facility License"),
            ("pharmacy", "Pharmacy License"),
            ("drug_store", "Drug Store License"),
            ("wholesale", "Wholesale License"),
            ("institutional", "Institutional Permit"),
            ("other", "Other"),
        ],
        tracking=True,
    )
    customer_license_number = fields.Char(index=True, tracking=True)
    customer_license_authority = fields.Char(tracking=True)
    customer_license_issue_date = fields.Date(tracking=True)
    customer_license_expiry = fields.Date(tracking=True)
    customer_license_attachment_ids = fields.Many2many(
        "ir.attachment",
        "medical_customer_license_attachment_rel",
        "partner_id",
        "attachment_id",
        string="Customer License Documents",
    )
    onboarding_source = fields.Selection(
        [
            ("crm", "CRM Opportunity"),
            ("direct", "Direct Onboarding"),
            ("migration", "Data Migration"),
            ("referral", "Referral"),
            ("other", "Other"),
        ],
        default="direct",
        tracking=True,
    )
    crm_lead_id = fields.Many2one(
        "crm.lead",
        string="Source Opportunity",
        ondelete="set null",
        tracking=True,
        check_company=True,
    )
    customer_approval_ids = fields.One2many(
        "medical.customer.approval",
        "partner_id",
        string="Customer Approvals",
    )
    customer_approval_count = fields.Integer(
        compute="_compute_customer_approval",
    )
    current_customer_approval_id = fields.Many2one(
        "medical.customer.approval",
        compute="_compute_customer_approval",
        string="Current Customer Approval",
    )

    @api.depends("customer_approval_ids.state", "customer_approval_ids.is_current")
    def _compute_customer_approval(self):
        for partner in self:
            partner.customer_approval_count = len(partner.customer_approval_ids)
            partner.current_customer_approval_id = partner.customer_approval_ids.filtered(
                "is_current"
            )[:1]

    @api.constrains("customer_code", "company_id")
    def _check_customer_code_unique(self):
        for partner in self.filtered("customer_code"):
            domain = [
                ("id", "!=", partner.id),
                ("customer_code", "=", partner.customer_code),
                ("company_id", "in", [False, partner.company_id.id]),
            ]
            if self.search_count(domain):
                raise ValidationError(self.env._("Customer code must be unique."))

    @api.constrains("tax_identification_number", "vat", "customer_license_number")
    def _check_medical_customer_identifiers_unique(self):
        for partner in self.filtered(lambda record: record.is_company and not record.parent_id):
            identifiers = [
                ("tax_identification_number", partner.tax_identification_number, "TIN"),
                ("vat", partner.vat, "Tax ID"),
                ("customer_license_number", partner.customer_license_number, "license number"),
            ]
            for field_name, value, label in identifiers:
                if value and self.search_count(
                    [("id", "!=", partner.id), (field_name, "=", value)]
                ):
                    raise ValidationError(
                        self.env._("Another customer already uses this %(label)s.", label=label)
                    )

    def _validate_medical_customer_onboarding(self):
        for partner in self:
            missing = []
            if not partner.name:
                missing.append(self.env._("Legal Name"))
            if not partner.medical_partner_type:
                missing.append(self.env._("Customer Type"))
            if not (partner.tax_identification_number or partner.vat):
                missing.append(self.env._("TIN / Tax ID"))
            if not (partner.phone or partner.mobile or partner.email):
                missing.append(self.env._("Phone, Mobile, or Email"))
            if not partner.territory_id:
                missing.append(self.env._("Sales Territory"))
            if not partner.user_id:
                missing.append(self.env._("Salesperson"))
            if not partner.customer_license_number:
                missing.append(self.env._("Customer License Number"))
            if not partner.customer_license_expiry:
                missing.append(self.env._("Customer License Expiry"))
            if missing:
                raise ValidationError(
                    self.env._(
                        "Complete the following customer onboarding fields before compliance approval: %(fields)s",
                        fields=", ".join(missing),
                    )
                )
            if partner.customer_license_expiry < fields.Date.context_today(partner):
                raise ValidationError(self.env._("The customer license is expired."))
        return True

    def action_submit_commercial_approval(self):
        submission_reasons = {
            partner.id: partner.commercial_block_reason
            or self.env._("New customer onboarding or commercial reapproval")
            for partner in self
        }
        result = super().action_submit_commercial_approval()
        approvals = self.env["medical.customer.approval"]
        for partner in self:
            current_approvals = partner.customer_approval_ids.filtered("is_current")
            current_approvals.filtered(
                lambda record: record.is_current and record.state not in ("approved", "rejected")
            ).write({"state": "superseded"})
            current_approvals.write({"is_current": False})
            approval = approvals.create(
                {
                    "partner_id": partner.id,
                    "lead_id": partner.crm_lead_id.id,
                    "company_id": partner.company_id.id or self.env.company.id,
                    "submission_reason": submission_reasons[partner.id],
                    "requested_credit_limit": partner.payment_credit_limit,
                    "requested_payment_term_id": partner.property_payment_term_id.id,
                    "requested_pricelist_id": partner.property_product_pricelist.id,
                    "requested_risk_category": partner.commercial_risk_category,
                    "attachment_ids": [
                        (6, 0, partner.customer_license_attachment_ids.ids)
                    ],
                }
            )
            approvals |= approval
            partner.message_post(
                body=self.env._("Customer onboarding submitted as %s.", approval.name)
            )
        if len(approvals) == 1:
            return self.env["medical.customer.approval"]._approval_action(approvals)
        return result

    @api.model
    def _cron_medical_customer_license_alerts(self):
        today = fields.Date.context_today(self)
        warning_date = fields.Date.add(today, days=90)
        customers = self.search(
            [
                ("commercial_status", "=", "active"),
                ("customer_license_expiry", "!=", False),
                ("customer_license_expiry", "<=", warning_date),
                ("user_id", "!=", False),
            ]
        )
        activity_type = self.env.ref("mail.mail_activity_data_todo")
        model_id = self.env["ir.model"]._get_id("res.partner")
        for customer in customers:
            days_left = (customer.customer_license_expiry - today).days
            summary = self.env._("Customer license expiry review")
            existing = self.env["mail.activity"].search_count(
                [
                    ("res_model_id", "=", model_id),
                    ("res_id", "=", customer.id),
                    ("activity_type_id", "=", activity_type.id),
                    ("summary", "=", summary),
                ]
            )
            if not existing:
                customer.activity_schedule(
                    "mail.mail_activity_data_todo",
                    date_deadline=max(today, customer.customer_license_expiry),
                    summary=summary,
                    note=self.env._(
                        "License %(license)s expires on %(date)s (%(days)s days remaining).",
                        license=customer.customer_license_number,
                        date=customer.customer_license_expiry,
                        days=days_left,
                    ),
                    user_id=customer.user_id.id,
                )
        return True

    def action_approve_commercial_customer(self):
        self.ensure_one()
        approval = self.current_customer_approval_id
        if not approval or approval.state not in (
            "sales_review",
            "compliance_review",
            "finance_review",
            "executive_review",
        ):
            raise ValidationError(self.env._("No staged customer approval is awaiting review."))
        dispatch = {
            "sales_review": approval.action_sales_approve,
            "compliance_review": approval.action_compliance_approve,
            "finance_review": approval.action_finance_approve,
            "executive_review": approval.action_executive_approve,
        }
        return dispatch[approval.state]()

    def action_reject_commercial_customer(self):
        self.ensure_one()
        if self.current_customer_approval_id:
            return self.current_customer_approval_id.action_reject()
        return super().action_reject_commercial_customer()

    def _finalize_medical_customer_approval(self, approval):
        self.ensure_one()
        if approval.partner_id != self:
            raise ValidationError(self.env._("The approval does not belong to this customer."))
        self._validate_medical_customer_onboarding()
        code = self.customer_code or self.env["ir.sequence"].next_by_code(
            "medical.customer"
        )
        self.with_context(skip_medical_crm_reapproval=True).write(
            {
                "customer_code": code,
                "payment_credit_limit": approval.requested_credit_limit,
                "property_payment_term_id": approval.requested_payment_term_id.id,
                "property_product_pricelist": approval.requested_pricelist_id.id,
                "commercial_risk_category": approval.requested_risk_category,
            }
        )
        super(ResPartner, self.with_context(skip_medical_crm_reapproval=True)).action_approve_commercial_customer()
        if self.crm_lead_id:
            self.crm_lead_id.message_post(
                body=self.env._("Customer %(customer)s approved as %(code)s.", customer=self.display_name, code=code)
            )
        return True

    def action_view_customer_approvals(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Customer Approvals"),
            "res_model": "medical.customer.approval",
            "view_mode": "list,form",
            "domain": [("partner_id", "=", self.id)],
            "context": {"default_partner_id": self.id},
        }

    def action_suspend_commercial_customer(self):
        if any(not partner.commercial_block_reason for partner in self):
            raise ValidationError(self.env._("Enter a suspension reason before suspending."))
        return super().action_suspend_commercial_customer()

    def action_block_commercial_customer(self):
        if any(not partner.commercial_block_reason for partner in self):
            raise ValidationError(self.env._("Enter a blocking reason before blocking."))
        return super().action_block_commercial_customer()

    def action_reactivate_commercial_customer(self):
        for partner in self:
            partner.with_context(skip_medical_crm_reapproval=True).write(
                {"commercial_status": "draft"}
            )
        return self.action_submit_commercial_approval()

    def _expired_commercial_licenses(self):
        expired = super()._expired_commercial_licenses()
        if (
            self.customer_license_expiry
            and self.customer_license_expiry < fields.Date.context_today(self)
        ):
            expired.append(self.env._("Customer license"))
        return expired

    def write(self, vals):
        active_partners = self.filtered(lambda partner: partner.commercial_status == "active")
        changed_fields = CONTROLLED_CUSTOMER_FIELDS.intersection(vals)
        result = super().write(vals)
        if (
            active_partners
            and changed_fields
            and not self.env.context.get("skip_medical_crm_reapproval")
        ):
            active_partners.with_context(skip_medical_crm_reapproval=True).write(
                {
                    "commercial_status": "draft",
                    "commercial_block_reason": self.env._(
                        "Controlled customer data changed; reapproval required."
                    ),
                }
            )
            for partner in active_partners:
                partner.message_post(
                    body=self.env._(
                        "Customer returned to Draft because controlled fields changed: %s",
                        ", ".join(sorted(changed_fields)),
                    )
                )
        return result
