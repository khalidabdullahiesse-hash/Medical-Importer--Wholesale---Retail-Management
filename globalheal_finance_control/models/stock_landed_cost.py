from odoo import _, fields, models
from odoo.exceptions import ValidationError

from .account_move import FINANCE_APPROVAL_STATES


class StockLandedCost(models.Model):
    _inherit = "stock.landed.cost"

    globalheal_import_shipment_id = fields.Many2one(
        "medical.import.shipment", copy=False, index=True, ondelete="restrict"
    )
    globalheal_finance_approval_state = fields.Selection(
        FINANCE_APPROVAL_STATES,
        default="not_required",
        required=True,
        tracking=True,
        copy=False,
    )
    globalheal_finance_request_reason = fields.Text(copy=False, tracking=True)
    globalheal_finance_approval_ids = fields.One2many(
        "globalheal.finance.approval", "landed_cost_id", copy=False
    )
    globalheal_finance_approval_count = fields.Integer(
        compute="_compute_globalheal_finance_approval_count"
    )

    def _compute_globalheal_finance_approval_count(self):
        for cost in self:
            cost.globalheal_finance_approval_count = len(
                cost.globalheal_finance_approval_ids
            )

    def _globalheal_finance_approval_required(self):
        self.ensure_one()
        threshold = self.company_id.globalheal_landed_cost_approval_threshold
        return bool(self.amount_total > 0 and self.amount_total > threshold)

    def _globalheal_set_finance_approval_state(self, state):
        self.write({"globalheal_finance_approval_state": state})
        return True

    def action_submit_globalheal_finance_approval(self):
        approvals = self.env["globalheal.finance.approval"]
        for cost in self:
            if cost.state != "draft":
                raise ValidationError(_("Only a draft landed cost can be submitted."))
            if not cost._globalheal_finance_approval_required():
                cost.globalheal_finance_approval_state = "not_required"
                continue
            if not cost.globalheal_finance_request_reason:
                raise ValidationError(_("Enter a Finance approval reason before submitting."))
            cost.globalheal_finance_approval_ids.filtered("is_current").write(
                {"is_current": False, "state": "cancelled"}
            )
            approval = approvals.create(
                {
                    "approval_type": "landed_cost",
                    "landed_cost_id": cost.id,
                    "company_id": cost.company_id.id,
                    "currency_id": cost.currency_id.id,
                    "amount": cost.amount_total,
                    "reason": cost.globalheal_finance_request_reason,
                }
            )
            cost.globalheal_finance_approval_state = "pending"
            approvals |= approval
        if len(approvals) == 1:
            return {
                "type": "ir.actions.act_window",
                "name": _("Finance Approval"),
                "res_model": "globalheal.finance.approval",
                "res_id": approvals.id,
                "view_mode": "form",
                "target": "current",
            }
        return True

    def action_view_globalheal_finance_approvals(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Finance Approvals"),
            "res_model": "globalheal.finance.approval",
            "view_mode": "list,form",
            "domain": [("landed_cost_id", "=", self.id)],
            "context": {"default_landed_cost_id": self.id},
        }

    def button_validate(self):
        for cost in self:
            if (
                cost._globalheal_finance_approval_required()
                and cost.globalheal_finance_approval_state != "approved"
            ):
                raise ValidationError(
                    _("Finance approval is required before posting this landed cost.")
                )
        result = super().button_validate()
        for cost in self.filtered("globalheal_import_shipment_id"):
            shipment = cost.globalheal_import_shipment_id
            shipment._globalheal_refresh_product_cost_sheet(cost)
            products = shipment.line_ids.product_id
            products.product_tmpl_id.with_context(
                skip_medical_price_expiry=True,
                medical_cost_source=cost.display_name,
            ).write(
                {
                    "medical_cost_effective_date": cost.date,
                    "medical_cost_source": cost.display_name,
                }
            )
            shipment.message_post(
                body=_(
                    "Landed cost %(cost)s was posted. Product valuation and the per-product cost sheet are now final.",
                    cost=cost.display_name,
                )
            )
        return result
