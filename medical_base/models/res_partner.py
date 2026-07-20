from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_manufacturer = fields.Boolean(index=True)
    is_pharmaceutical_supplier = fields.Boolean(string="Pharmaceutical Supplier", index=True)
    import_license_number = fields.Char(index=True)
    import_license_expiry = fields.Date()
    medical_partner_type = fields.Selection(
        [("manufacturer", "Manufacturer"), ("importer", "Importer"),
         ("wholesaler", "Wholesaler"), ("pharmacy", "Pharmacy / Retailer"),
         ("hospital", "Hospital / Clinic"), ("government", "Government / NGO"),
         ("laboratory", "Laboratory")], string="Medical Business Type", index=True,
    )
    pharmacy_license_number = fields.Char(index=True)
    pharmacy_license_expiry = fields.Date()
    wholesale_license_number = fields.Char(index=True)
    wholesale_license_expiry = fields.Date()
    tax_identification_number = fields.Char(string="TIN")
    responsible_pharmacist = fields.Char()
    responsible_pharmacist_license = fields.Char()
    payment_credit_limit = fields.Monetary(string="Medical Credit Limit", currency_field="currency_id")
    permit_notes = fields.Text()
