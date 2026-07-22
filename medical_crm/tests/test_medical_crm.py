from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestMedicalCrm(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= (
            cls.env.ref("medical_crm.group_medical_crm_sales_manager")
            | cls.env.ref("medical_crm.group_medical_crm_compliance_reviewer")
            | cls.env.ref("medical_crm.group_medical_crm_finance_approver")
            | cls.env.ref("medical_crm.group_medical_crm_executive_approver")
        )
        cls.territory = cls.env["medical.sales.territory"].create(
            {
                "name": "Addis Ababa Central",
                "code": "AA-C",
                "manager_id": cls.env.user.id,
            }
        )

    def _lead(self, suffix="A"):
        return self.env["crm.lead"].create(
            {
                "name": f"Hospital supply opportunity {suffix}",
                "type": "opportunity",
                "partner_name": f"Global Hospital {suffix}",
                "contact_name": "Procurement Manager",
                "email_from": f"buyer-{suffix.lower()}@example.com",
                "phone": f"+251900000{suffix}",
                "user_id": self.env.user.id,
                "medical_customer_type": "hospital",
                "territory_id": self.territory.id,
                "tax_identification_number": f"TIN-{suffix}",
                "customer_license_type": "health_facility",
                "customer_license_number": f"LIC-{suffix}",
                "customer_license_authority": "Health Regulator",
                "customer_license_expiry": fields.Date.today() + timedelta(days=365),
            }
        )

    def _onboard(self, suffix="A", risk="medium"):
        lead = self._lead(suffix)
        lead.action_create_medical_customer_onboarding()
        partner = lead.partner_id
        partner.commercial_risk_category = risk
        partner.action_submit_commercial_approval()
        return lead, partner, partner.current_customer_approval_id

    def test_opportunity_creates_draft_customer(self):
        lead = self._lead()
        lead.action_create_medical_customer_onboarding()
        self.assertTrue(lead.partner_id)
        self.assertEqual(lead.partner_id.commercial_status, "draft")
        self.assertEqual(lead.partner_id.crm_lead_id, lead)
        self.assertEqual(lead.partner_id.medical_partner_type, "hospital")

    def test_staged_approval_activates_customer(self):
        _lead, partner, approval = self._onboard()
        self.assertEqual(approval.state, "sales_review")
        approval.action_sales_approve()
        approval.action_compliance_approve()
        approval.action_finance_approve()
        self.assertEqual(approval.state, "approved")
        self.assertEqual(partner.commercial_status, "active")
        self.assertTrue(partner.customer_code)

    def test_high_risk_customer_requires_executive(self):
        _lead, partner, approval = self._onboard("B", risk="high")
        approval.action_sales_approve()
        approval.action_compliance_approve()
        approval.action_finance_approve()
        self.assertEqual(approval.state, "executive_review")
        self.assertEqual(partner.commercial_status, "pending")
        approval.action_executive_approve()
        self.assertEqual(partner.commercial_status, "active")

    def test_missing_required_data_blocks_compliance(self):
        _lead, partner, approval = self._onboard("C")
        partner.customer_license_expiry = False
        approval.action_sales_approve()
        with self.assertRaisesRegex(ValidationError, "Customer License Expiry"):
            approval.action_compliance_approve()

    def test_duplicate_tin_is_rejected(self):
        first = self._lead("D")
        first.action_create_medical_customer_onboarding()
        duplicate = self._lead("E")
        duplicate.tax_identification_number = first.tax_identification_number
        with self.assertRaisesRegex(ValidationError, "already uses this TIN"):
            duplicate.action_create_medical_customer_onboarding()

    def test_controlled_change_requires_reapproval(self):
        _lead, partner, approval = self._onboard("F")
        approval.action_sales_approve()
        approval.action_compliance_approve()
        approval.action_finance_approve()
        partner.payment_credit_limit = 1000.0
        self.assertEqual(partner.commercial_status, "draft")
        self.assertIn("reapproval required", partner.commercial_block_reason)

    def test_rejection_requires_a_reason(self):
        _lead, _partner, approval = self._onboard("G")
        with self.assertRaisesRegex(ValidationError, "rejection reason"):
            approval.action_reject()

    def test_license_alert_is_scheduled_once(self):
        _lead, partner, approval = self._onboard("H")
        partner.customer_license_expiry = fields.Date.today() + timedelta(days=30)
        approval.action_sales_approve()
        approval.action_compliance_approve()
        approval.action_finance_approve()
        self.env["res.partner"]._cron_medical_customer_license_alerts()
        activities = self.env["mail.activity"].search(
            [
                ("res_model", "=", "res.partner"),
                ("res_id", "=", partner.id),
                ("summary", "=", "Customer license expiry review"),
            ]
        )
        self.assertEqual(len(activities), 1)
        self.env["res.partner"]._cron_medical_customer_license_alerts()
        self.assertEqual(
            self.env["mail.activity"].search_count(
                [
                    ("res_model", "=", "res.partner"),
                    ("res_id", "=", partner.id),
                    ("summary", "=", "Customer license expiry review"),
                ]
            ),
            1,
        )
