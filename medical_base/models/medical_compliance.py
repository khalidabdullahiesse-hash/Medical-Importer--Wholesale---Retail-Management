from datetime import timedelta

from odoo import api, fields, models


class MedicalImportShipment(models.Model):
    _name = "medical.import.shipment"
    _description = "Medical Import Shipment"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "arrival_date desc, name desc"

    name = fields.Char(required=True, default="New", copy=False, tracking=True)
    supplier_id = fields.Many2one("res.partner", required=True, tracking=True)
    purchase_order_ids = fields.Many2many("purchase.order", string="Purchase Orders")
    country_of_origin_id = fields.Many2one("res.country")
    transport_mode = fields.Selection([("air", "Air"), ("sea", "Sea"), ("road", "Road")])
    airway_bill = fields.Char(string="AWB / Bill of Lading", index=True)
    proforma_invoice = fields.Char()
    commercial_invoice = fields.Char()
    import_permit_number = fields.Char(index=True)
    permit_issue_date = fields.Date()
    permit_expiry_date = fields.Date()
    letter_of_credit = fields.Char(string="Letter of Credit / Payment Reference")
    departure_date = fields.Date()
    expected_arrival_date = fields.Date(tracking=True)
    arrival_date = fields.Date(tracking=True)
    customs_entry_number = fields.Char(index=True)
    customs_clearance_date = fields.Date()
    freight_forwarder_id = fields.Many2one("res.partner")
    clearing_agent_id = fields.Many2one("res.partner")
    currency_id = fields.Many2one("res.currency", default=lambda self: self.env.company.currency_id)
    goods_value = fields.Monetary(currency_field="currency_id")
    freight_cost = fields.Monetary(currency_field="currency_id")
    insurance_cost = fields.Monetary(currency_field="currency_id")
    customs_duty = fields.Monetary(currency_field="currency_id")
    other_landed_cost = fields.Monetary(currency_field="currency_id")
    total_landed_cost = fields.Monetary(compute="_compute_total", currency_field="currency_id", store=True)
    cold_chain = fields.Boolean()
    min_temperature = fields.Float()
    max_temperature = fields.Float()
    temperature_excursion = fields.Boolean(tracking=True)
    line_ids = fields.One2many("medical.import.shipment.line", "shipment_id")
    document_ids = fields.One2many("medical.compliance.document", "shipment_id")
    state = fields.Selection([("draft", "Draft"), ("in_transit", "In Transit"),
        ("customs", "Customs Clearance"), ("quarantine", "Quality Quarantine"),
        ("released", "Released"), ("closed", "Closed"), ("cancelled", "Cancelled")],
        default="draft", required=True, tracking=True)
    notes = fields.Text()

    @api.depends("goods_value", "freight_cost", "insurance_cost", "customs_duty", "other_landed_cost")
    def _compute_total(self):
        for rec in self:
            rec.total_landed_cost = sum((rec.goods_value, rec.freight_cost, rec.insurance_cost,
                                         rec.customs_duty, rec.other_landed_cost))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("medical.import.shipment") or "New"
        return super().create(vals_list)

    def action_in_transit(self): self.write({"state": "in_transit"})
    def action_customs(self): self.write({"state": "customs"})
    def action_quarantine(self): self.write({"state": "quarantine"})
    def action_release(self): self.write({"state": "released"})
    def action_close(self): self.write({"state": "closed"})
    def action_cancel(self): self.write({"state": "cancelled"})

    @api.model
    def get_medical_operations_dashboard(self):
        """Return the small, actionable dataset used by Medical Operations home."""
        today = fields.Date.context_today(self)
        document_deadline = today + timedelta(days=30)

        def shipment_count(domain):
            return self.search_count(domain)

        documents = self.env["medical.compliance.document"]
        temperature_logs = self.env["medical.temperature.log"]
        recalls = self.env["medical.recall"]

        recent_shipments = self.search(
            [("state", "!=", "cancelled")],
            order="write_date desc, id desc",
            limit=6,
        )
        state_labels = dict(self._fields["state"].selection)

        return {
            "company_name": self.env.company.display_name,
            "date_label": today.strftime("%B %Y"),
            "server_today": fields.Date.to_string(today),
            "document_deadline": fields.Date.to_string(document_deadline),
            "overview": {
                "active_shipments": shipment_count(
                    [("state", "in", ["draft", "in_transit", "customs", "quarantine", "released"])]
                ),
                "in_transit": shipment_count([("state", "=", "in_transit")]),
                "in_customs": shipment_count([("state", "=", "customs")]),
                "in_quarantine": shipment_count([("state", "=", "quarantine")]),
            },
            "attention": {
                "documents_expiring": documents.search_count(
                    [
                        ("active", "=", True),
                        ("expiry_date", ">=", today),
                        ("expiry_date", "<=", document_deadline),
                    ]
                ),
                "temperature_excursions": temperature_logs.search_count(
                    [("excursion", "=", True)]
                ),
                "open_recalls": recalls.search_count(
                    [("state", "in", ["draft", "notified", "recovering"])]
                ),
                "overdue_arrivals": shipment_count(
                    [
                        ("state", "in", ["draft", "in_transit", "customs"]),
                        ("expected_arrival_date", "<", today),
                    ]
                ),
            },
            "workflow": {
                "draft": shipment_count([("state", "=", "draft")]),
                "in_transit": shipment_count([("state", "=", "in_transit")]),
                "customs": shipment_count([("state", "=", "customs")]),
                "quarantine": shipment_count([("state", "=", "quarantine")]),
                "released": shipment_count([("state", "=", "released")]),
                "closed": shipment_count([("state", "=", "closed")]),
            },
            "recent_shipments": [
                {
                    "id": shipment.id,
                    "name": shipment.name,
                    "supplier": shipment.supplier_id.display_name,
                    "arrival": fields.Date.to_string(
                        shipment.expected_arrival_date or shipment.arrival_date
                    ) or "—",
                    "cold_chain": shipment.cold_chain,
                    "state": state_labels.get(shipment.state, shipment.state),
                    "state_key": shipment.state,
                }
                for shipment in recent_shipments
            ],
        }


class MedicalImportShipmentLine(models.Model):
    _name = "medical.import.shipment.line"
    _description = "Medical Import Shipment Line"

    shipment_id = fields.Many2one("medical.import.shipment", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", required=True)
    quantity = fields.Float(required=True)
    uom_id = fields.Many2one("uom.uom", required=True)
    batch_number = fields.Char(required=True)
    manufacturing_date = fields.Date()
    expiry_date = fields.Date(required=True)
    unit_cost = fields.Monetary(currency_field="currency_id")
    currency_id = fields.Many2one(related="shipment_id.currency_id")
    coa_received = fields.Boolean(string="CoA Received")
    registration_verified = fields.Boolean()


class MedicalComplianceDocument(models.Model):
    _name = "medical.compliance.document"
    _description = "Medical Compliance Document"
    _order = "expiry_date, name"

    name = fields.Char(required=True)
    document_type = fields.Selection([("import_permit", "Import Permit"), ("product_registration", "Product Registration"),
        ("coa", "Certificate of Analysis"), ("gmp", "GMP Certificate"), ("free_sale", "Free Sale Certificate"),
        ("pharmacy_license", "Pharmacy License"), ("wholesale_license", "Wholesale License"),
        ("other", "Other")], required=True)
    reference = fields.Char(index=True)
    partner_id = fields.Many2one("res.partner")
    product_id = fields.Many2one("product.template")
    shipment_id = fields.Many2one("medical.import.shipment", ondelete="cascade")
    issue_date = fields.Date()
    expiry_date = fields.Date(index=True)
    issuing_authority = fields.Char()
    attachment = fields.Binary(attachment=True)
    attachment_filename = fields.Char()
    active = fields.Boolean(default=True)
    notes = fields.Text()


class MedicalTemperatureLog(models.Model):
    _name = "medical.temperature.log"
    _description = "Cold Chain Temperature Log"
    _order = "recorded_at desc"

    recorded_at = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    location_id = fields.Many2one("stock.location")
    shipment_id = fields.Many2one("medical.import.shipment")
    lot_id = fields.Many2one("stock.lot")
    temperature = fields.Float(required=True)
    humidity = fields.Float()
    min_allowed = fields.Float()
    max_allowed = fields.Float()
    excursion = fields.Boolean(compute="_compute_excursion", store=True)
    device_reference = fields.Char()
    recorded_by_id = fields.Many2one("res.users", default=lambda self: self.env.user)
    corrective_action = fields.Text()

    @api.depends("temperature", "min_allowed", "max_allowed")
    def _compute_excursion(self):
        for rec in self:
            rec.excursion = rec.temperature < rec.min_allowed or rec.temperature > rec.max_allowed


class MedicalRecall(models.Model):
    _name = "medical.recall"
    _description = "Medical Product Recall"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "recall_date desc"

    name = fields.Char(required=True, tracking=True)
    recall_date = fields.Date(required=True, default=fields.Date.context_today)
    recall_class = fields.Selection([("1", "Class I - Serious"), ("2", "Class II - Temporary/Reversible"),
                                     ("3", "Class III - Low Risk")], required=True, tracking=True)
    reason = fields.Text(required=True)
    product_id = fields.Many2one("product.product", required=True)
    lot_ids = fields.Many2many("stock.lot", required=True)
    authority_reference = fields.Char()
    responsible_user_id = fields.Many2one("res.users", string="Recall Coordinator", default=lambda self: self.env.user, required=True)
    affected_quantity = fields.Float()
    recovered_quantity = fields.Float()
    disposal_method = fields.Text()
    state = fields.Selection([("draft", "Draft"), ("notified", "Customers Notified"),
        ("recovering", "Recovering"), ("closed", "Closed"), ("cancelled", "Cancelled")],
        default="draft", tracking=True, required=True)

    def action_notify(self): self.write({"state": "notified"})
    def action_recover(self): self.write({"state": "recovering"})
    def action_close(self): self.write({"state": "closed"})
    def action_cancel(self): self.write({"state": "cancelled"})
