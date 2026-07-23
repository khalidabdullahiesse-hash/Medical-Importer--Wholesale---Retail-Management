def migrate(cr, version):
    from odoo.api import Environment
    from odoo import SUPERUSER_ID

    env = Environment(cr, SUPERUSER_ID, {})
    env["res.company"].search([]).action_generate_medical_pricelists()
