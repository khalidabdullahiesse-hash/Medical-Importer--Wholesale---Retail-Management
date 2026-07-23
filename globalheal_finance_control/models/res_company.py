from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    globalheal_vendor_bill_approval_threshold = fields.Monetary(
        string="Vendor Bill Approval Threshold",
        default=0.0,
        currency_field="currency_id",
        help="Vendor bills above this amount require Finance approval. Zero requires approval for every positive bill.",
    )
    globalheal_payment_approval_threshold = fields.Monetary(
        string="Outgoing Payment Approval Threshold",
        default=0.0,
        currency_field="currency_id",
        help="Outgoing payments above this amount require Finance approval. Zero requires approval for every positive payment.",
    )
    globalheal_credit_note_approval_threshold = fields.Monetary(
        string="Customer Credit Note Approval Threshold",
        default=0.0,
        currency_field="currency_id",
        help="Customer credit notes above this amount require Finance approval. Zero requires approval for every positive credit note.",
    )
    globalheal_landed_cost_approval_threshold = fields.Monetary(
        string="Landed Cost Approval Threshold",
        default=0.0,
        currency_field="currency_id",
        help="Landed costs above this amount require Finance approval. Zero requires approval for every positive landed cost.",
    )
    globalheal_auto_create_shipment_landed_cost = fields.Boolean(
        string="Automatically Calculate Import Landed Cost",
        default=True,
        help="Create and calculate a draft landed-cost document when an import shipment receipt is closed.",
    )
    globalheal_cfo_approval_threshold = fields.Monetary(
        string="CFO Approval Threshold",
        default=1000000.0,
        currency_field="currency_id",
        help="Finance approvals at or above this amount require a CFO approver.",
    )
