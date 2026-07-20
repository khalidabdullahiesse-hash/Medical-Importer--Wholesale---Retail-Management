from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Make all existing Inventory products sellable after module upgrades."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    products = env["product.template"].search([("sale_ok", "=", False)])
    products.with_context(medical_base_force_sale_ok=True).write({"sale_ok": True})
