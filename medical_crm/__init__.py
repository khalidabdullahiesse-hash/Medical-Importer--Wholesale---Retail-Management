from . import models


def post_init_hook(env):
    """Give migrated trading customers stable codes without changing their status."""
    customers = env["res.partner"].search(
        [("customer_rank", ">", 0), ("customer_code", "=", False)]
    )
    for customer in customers:
        customer.with_context(skip_medical_crm_reapproval=True).write(
            {
                "customer_code": env["ir.sequence"].next_by_code("medical.customer"),
                "onboarding_source": "migration",
            }
        )
