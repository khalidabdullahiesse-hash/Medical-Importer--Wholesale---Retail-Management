from odoo import api, fields, models
from odoo.exceptions import ValidationError


class CrmLead(models.Model):
    _inherit = "crm.lead"

    medical_customer_type = fields.Selection(
        [
            ("hospital", "Hospital"),
            ("clinic", "Clinic"),
            ("pharmacy", "Pharmacy"),
            ("drug_store", "Drug Store"),
            ("wholesaler", "Wholesaler"),
            ("institutional", "Institutional Buyer"),
        ],
        string="Customer Type",
        tracking=True,
    )
    territory_id = fields.Many2one(
        "medical.sales.territory",
        string="Sales Territory",
        tracking=True,
        check_company=True,
    )
    tax_identification_number = fields.Char(string="TIN", tracking=True)
    trade_name = fields.Char(tracking=True)
    sub_city = fields.Char(tracking=True)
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
    customer_license_number = fields.Char(tracking=True)
    customer_license_authority = fields.Char(tracking=True)
    customer_license_expiry = fields.Date(tracking=True)
    expected_monthly_demand = fields.Float(tracking=True)
    product_interest = fields.Text(string="Products / Therapeutic Interests")
    competitor_information = fields.Text()
    onboarding_partner_status = fields.Selection(
        related="partner_id.commercial_status",
        string="Customer Onboarding Status",
        readonly=True,
    )

    def _find_medical_customer_duplicate(self):
        self.ensure_one()
        Partner = self.env["res.partner"]
        checks = [
            ("tax_identification_number", self.tax_identification_number, "TIN"),
            ("customer_license_number", self.customer_license_number, "license number"),
            ("email", self.email_from, "email"),
            ("phone", self.phone, "phone"),
        ]
        for field_name, value, label in checks:
            if value:
                partner = Partner.search([(field_name, "=", value)], limit=1)
                if partner:
                    return partner, label
        return Partner, False

    def action_create_medical_customer_onboarding(self):
        self.ensure_one()
        if self.partner_id:
            return {
                "type": "ir.actions.act_window",
                "res_model": "res.partner",
                "res_id": self.partner_id.id,
                "view_mode": "form",
            }
        missing = []
        if not (self.partner_name or self.contact_name):
            missing.append(self.env._("Company or Contact Name"))
        if not self.medical_customer_type:
            missing.append(self.env._("Customer Type"))
        if not (self.email_from or self.phone):
            missing.append(self.env._("Phone or Email"))
        if missing:
            raise ValidationError(
                self.env._(
                    "Complete these opportunity fields before onboarding: %s",
                    ", ".join(missing),
                )
            )
        duplicate, duplicate_label = self._find_medical_customer_duplicate()
        if duplicate:
            raise ValidationError(
                self.env._(
                    "A customer named %(customer)s already uses this %(label)s.",
                    customer=duplicate.display_name,
                    label=duplicate_label,
                )
            )
        partner = self.env["res.partner"].create(
            {
                "name": self.partner_name or self.contact_name,
                "trade_name": self.trade_name,
                "is_company": bool(self.partner_name),
                "company_type": "company" if self.partner_name else "person",
                "company_id": self.company_id.id or self.env.company.id,
                "email": self.email_from,
                "phone": self.phone,
                "street": self.street,
                "street2": self.street2,
                "city": self.city,
                "sub_city": self.sub_city,
                "state_id": self.state_id.id,
                "zip": self.zip,
                "country_id": self.country_id.id,
                "user_id": self.user_id.id,
                "medical_partner_type": self.medical_customer_type,
                "territory_id": self.territory_id.id,
                "tax_identification_number": self.tax_identification_number,
                "customer_license_type": self.customer_license_type,
                "customer_license_number": self.customer_license_number,
                "customer_license_authority": self.customer_license_authority,
                "customer_license_expiry": self.customer_license_expiry,
                "commercial_status": "draft",
                "onboarding_source": "crm",
                "crm_lead_id": self.id,
            }
        )
        self.write(
            {
                "partner_id": partner.id,
                "stage_id": self.env.ref(
                    "medical_crm.crm_stage_customer_onboarding"
                ).id,
            }
        )
        self.message_post(
            body=self.env._("Draft customer onboarding created for %s.", partner.display_name)
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "res.partner",
            "res_id": partner.id,
            "view_mode": "form",
        }

    def action_open_medical_customer_approval(self):
        self.ensure_one()
        if not self.partner_id:
            raise ValidationError(self.env._("Create customer onboarding first."))
        return self.partner_id.action_view_customer_approvals()

    def action_set_won(self):
        for lead in self.filtered(lambda record: record.type == "opportunity"):
            if not lead.partner_id or lead.partner_id.commercial_status != "active":
                raise ValidationError(
                    self.env._("Approve and activate the customer before marking this opportunity Won.")
                )
        return super().action_set_won()
