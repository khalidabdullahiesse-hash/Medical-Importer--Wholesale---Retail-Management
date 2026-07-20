from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    generic_name = fields.Char(index=True)
    brand_name = fields.Char(index=True)
    active_ingredient = fields.Char()
    dosage_strength = fields.Char()
    dosage_form = fields.Selection(
        selection=[
            ("tablet", "Tablet"),
            ("capsule", "Capsule"),
            ("syrup", "Syrup"),
            ("injection", "Injection"),
            ("cream", "Cream"),
            ("drops", "Drops"),
            ("powder", "Powder"),
            ("solution", "Solution"),
            ("suspension", "Suspension"),
            ("suppository", "Suppository"),
            ("inhaler", "Inhaler"),
            ("device", "Medical Device"),
            ("consumable", "Medical Consumable"),
            ("other", "Other"),
        ]
    )
    manufacturer_id = fields.Many2one(
        comodel_name="res.partner",
        string="Manufacturer",
        domain="[('is_manufacturer', '=', True)]",
        ondelete="restrict",
    )
    country_of_origin_id = fields.Many2one(
        comodel_name="res.country",
        string="Country of Origin",
        ondelete="restrict",
    )
    registration_number = fields.Char(
        string="Regulatory Registration Number",
        index=True,
    )
    drug_schedule = fields.Selection(
        selection=[
            ("otc", "Over the Counter (OTC)"),
            ("rx", "Prescription (Rx)"),
            ("controlled", "Controlled"),
        ],
        required=False,
        default=False,
        index=True,
    )
    regulatory_classification_reviewed = fields.Boolean(
        string="Regulatory Classification Reviewed",
        default=False,
        index=True,
        help="Must be checked by an authorized reviewer before this product can be sold.",
    )
    prescription_required = fields.Boolean(
        compute="_compute_prescription_required",
        inverse="_inverse_prescription_required",
        store=True,
        readonly=False,
        help="Defaults from the drug schedule and can be overridden manually.",
    )
    cold_chain = fields.Boolean(index=True)
    storage_temp_min = fields.Float(string="Minimum Storage Temperature (°C)")
    storage_temp_max = fields.Float(string="Maximum Storage Temperature (°C)")
    storage_instructions = fields.Text()
    hazard_classification = fields.Char()
    max_retail_price = fields.Monetary(
        string="Maximum Retail Price",
        currency_field="currency_id",
    )
    regulatory_approval_date = fields.Date()
    regulatory_expiry_date = fields.Date()
    therapeutic_category_id = fields.Many2one(
        comodel_name="medical.therapeutic.category",
        string="Therapeutic Category",
        ondelete="restrict",
        index=True,
    )
    medical_product_type = fields.Selection(
        [("medicine", "Medicine"), ("device", "Medical Device"),
         ("consumable", "Medical Consumable"), ("diagnostic", "Diagnostic"),
         ("supplement", "Supplement")], default="medicine", required=True, index=True,
    )
    registration_holder_id = fields.Many2one("res.partner", string="Registration Holder")
    registration_authority = fields.Char(default="EFDA")
    atc_code = fields.Char(string="ATC Code", index=True)
    gtin = fields.Char(string="GTIN / UDI", index=True)
    pack_size = fields.Char(help="For example: 10 blisters x 10 tablets.")
    unit_of_measure_description = fields.Char(string="Pack/Dispensing Unit")
    shelf_life_months = fields.Integer()
    minimum_remaining_shelf_life_days = fields.Integer(
        default=180, help="Minimum remaining shelf life accepted at receipt or sale.")
    quarantine_required = fields.Boolean(default=True)
    quality_certificate_required = fields.Boolean(string="Certificate of Analysis Required", default=True)
    narcotic_psychotropic = fields.Boolean(string="Narcotic / Psychotropic")
    medical_notes = fields.Text()

    @api.depends("drug_schedule")
    def _compute_prescription_required(self):
        """Set the normal prescription requirement for the selected schedule."""
        for product in self:
            product.prescription_required = product.drug_schedule in ("rx", "controlled")

    def _inverse_prescription_required(self):
        """Allow users to store an explicit exception to the computed default."""
        return

    @api.model_create_multi
    def create(self, vals_list):
        """Make products created from Inventory sellable in Sales by default."""
        if isinstance(vals_list, dict):
            vals_list = [vals_list]
        for vals in vals_list:
            vals.setdefault("sale_ok", True)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("sale_ok") and not self.env.context.get("medical_base_force_sale_ok"):
            schedule = vals.get("drug_schedule")
            reviewed = vals.get("regulatory_classification_reviewed")
            for product in self:
                if not (schedule or product.drug_schedule) or not (
                    reviewed if "regulatory_classification_reviewed" in vals
                    else product.regulatory_classification_reviewed
                ):
                    vals = dict(vals, sale_ok=False)
                    break
        return super().write(vals)
