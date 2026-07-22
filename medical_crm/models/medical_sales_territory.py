from odoo import fields, models


class MedicalSalesTerritory(models.Model):
    _name = "medical.sales.territory"
    _description = "Medical Sales Territory"
    _order = "name"
    _check_company_auto = True

    name = fields.Char(required=True, index=True)
    code = fields.Char(required=True, index=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    manager_id = fields.Many2one(
        "res.users",
        string="Territory Manager",
        domain="[('company_ids', 'in', company_id)]",
        check_company=True,
    )
    team_id = fields.Many2one(
        "crm.team",
        string="Sales Team",
        check_company=True,
    )
    region_notes = fields.Text(
        help="Regions, cities, sub-cities, or other geographic boundaries covered."
    )

    _code_company_unique = models.Constraint(
        "UNIQUE(code, company_id)",
        "The territory code must be unique per company.",
    )

