from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


COMMERCIAL_STATUS_SELECTION = [
    ("draft", "Draft"),
    ("pending", "Pending Approval"),
    ("active", "Active"),
    ("suspended", "Suspended"),
    ("blocked", "Blocked"),
    ("inactive", "Inactive"),
    ("rejected", "Rejected"),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    commercial_status = fields.Selection(
        COMMERCIAL_STATUS_SELECTION,
        default="draft",
        required=True,
        index=True,
        tracking=True,
        copy=False,
    )
    sales_channel = fields.Selection(
        [
            ("wholesale", "Wholesale"),
            ("pharmacy", "Pharmacy"),
            ("retail", "Retail"),
            ("institutional", "Institutional"),
            ("government", "Government / NGO"),
        ],
        tracking=True,
    )
    sales_territory = fields.Char(index=True, tracking=True)
    commercial_risk_category = fields.Selection(
        [("low", "Low"), ("medium", "Medium"), ("high", "High")],
        default="medium",
        tracking=True,
    )
    commercial_block_reason = fields.Text(tracking=True, copy=False)
    commercial_submitted_by_id = fields.Many2one(
        "res.users", readonly=True, copy=False
    )
    commercial_submitted_date = fields.Datetime(readonly=True, copy=False)
    commercial_approved_by_id = fields.Many2one(
        "res.users", readonly=True, copy=False
    )
    commercial_approved_date = fields.Datetime(readonly=True, copy=False)

    def _assign_medical_channel_pricelist(self):
        for partner in self:
            if not partner.sales_channel:
                continue
            company = partner.company_id or self.env.company
            pricelist = company._medical_pricelist_for_channel(partner.sales_channel)
            if pricelist:
                # This is a deterministic system assignment derived from the
                # approved channel, not a manual commercial-term exception.
                partner.with_context(
                    skip_medical_crm_reapproval=True
                ).property_product_pricelist = pricelist

    @api.onchange("sales_channel")
    def _onchange_medical_sales_channel(self):
        self._assign_medical_channel_pricelist()

    def _ensure_commercial_approver(self):
        if not self.env.user.has_group(
            "medical_sales_control.group_medical_sales_customer_approver"
        ):
            raise AccessError(self.env._("Only a customer approver can perform this action."))

    def action_submit_commercial_approval(self):
        for partner in self:
            if partner.commercial_status not in ("draft", "rejected", "inactive"):
                raise ValidationError(
                    self.env._("Only draft, rejected, or inactive customers can be submitted.")
                )
            partner.write(
                {
                    "commercial_status": "pending",
                    "commercial_submitted_by_id": self.env.user.id,
                    "commercial_submitted_date": fields.Datetime.now(),
                    "commercial_block_reason": False,
                }
            )
            partner._assign_medical_channel_pricelist()
        return True

    def action_approve_commercial_customer(self):
        self._ensure_commercial_approver()
        for partner in self:
            if partner.commercial_status != "pending":
                raise ValidationError(self.env._("Only pending customers can be approved."))
            partner.write(
                {
                    "commercial_status": "active",
                    "commercial_approved_by_id": self.env.user.id,
                    "commercial_approved_date": fields.Datetime.now(),
                    "commercial_block_reason": False,
                }
            )
        return True

    def action_reject_commercial_customer(self):
        self._ensure_commercial_approver()
        self.write({"commercial_status": "rejected"})
        return True

    def action_suspend_commercial_customer(self):
        self._ensure_commercial_approver()
        self.write({"commercial_status": "suspended"})
        return True

    def action_block_commercial_customer(self):
        self._ensure_commercial_approver()
        self.write({"commercial_status": "blocked"})
        return True

    def action_reactivate_commercial_customer(self):
        self._ensure_commercial_approver()
        self.write(
            {
                "commercial_status": "active",
                "commercial_approved_by_id": self.env.user.id,
                "commercial_approved_date": fields.Datetime.now(),
                "commercial_block_reason": False,
            }
        )
        return True

    def _expired_commercial_licenses(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        licenses = [
            (self.import_license_expiry, self.env._("Import licence")),
            (self.wholesale_license_expiry, self.env._("Wholesale licence")),
            (self.pharmacy_license_expiry, self.env._("Pharmacy licence")),
        ]
        return [label for expiry, label in licenses if expiry and expiry < today]
