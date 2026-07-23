from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    globalheal_vendor_bill_approval_threshold = fields.Monetary(
        related="company_id.globalheal_vendor_bill_approval_threshold",
        readonly=False,
    )
    globalheal_payment_approval_threshold = fields.Monetary(
        related="company_id.globalheal_payment_approval_threshold",
        readonly=False,
    )
    globalheal_credit_note_approval_threshold = fields.Monetary(
        related="company_id.globalheal_credit_note_approval_threshold",
        readonly=False,
    )
    globalheal_landed_cost_approval_threshold = fields.Monetary(
        related="company_id.globalheal_landed_cost_approval_threshold",
        readonly=False,
    )
    globalheal_auto_create_shipment_landed_cost = fields.Boolean(
        related="company_id.globalheal_auto_create_shipment_landed_cost",
        readonly=False,
    )
    globalheal_cfo_approval_threshold = fields.Monetary(
        related="company_id.globalheal_cfo_approval_threshold",
        readonly=False,
    )
