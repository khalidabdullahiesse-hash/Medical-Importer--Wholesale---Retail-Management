from . import models


def post_init_hook(env):
    """Make all existing Inventory products sellable in Sales."""
    products = env["product.template"].search([("sale_ok", "=", False)])
    products.with_context(medical_base_force_sale_ok=True).write({"sale_ok": True})
