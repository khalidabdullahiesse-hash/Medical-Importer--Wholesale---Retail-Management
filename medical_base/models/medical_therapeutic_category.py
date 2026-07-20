from odoo import fields, models


class MedicalTherapeuticCategory(models.Model):
    _name = "medical.therapeutic.category"
    _description = "Medical Therapeutic Category"
    _order = "name, code"

    name = fields.Char(required=True, index=True)
    code = fields.Char(index=True)
