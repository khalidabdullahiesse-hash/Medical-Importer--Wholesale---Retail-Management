from . import models


def post_init_hook(env):
    """Keep existing trading customers operational when the module is installed."""
    customers = env["res.partner"].search(
        [("customer_rank", ">", 0), ("commercial_status", "=", "draft")]
    )
    customers.write({"commercial_status": "active"})
    env["res.company"].search([]).action_generate_medical_pricelists()
