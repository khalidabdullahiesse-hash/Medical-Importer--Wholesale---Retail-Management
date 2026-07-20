"""Enable FEFO product settings for products with no internal stock.

Run through ``odoo shell``. The script rolls back by default; set the environment
variable ``COMMIT_FEFO_MIGRATION=1`` to commit after reviewing the trial output.
"""

import os


stocked_templates = env["stock.quant"].search(
    [
        ("location_id.usage", "=", "internal"),
        ("quantity", "!=", 0),
    ]
).mapped("product_id.product_tmpl_id")
Product = env["product.template"].with_context(active_test=False)
targets = Product.search(
    [("id", "not in", stocked_templates.ids)]
)
pending = targets.filtered(
    lambda product: not product.is_storable
    or product.tracking != "lot"
    or not product.use_expiration_date
)

print("FEFO_MIGRATION_STOCKED=%s" % len(stocked_templates))
print("FEFO_MIGRATION_TARGETS=%s" % len(targets))
print("FEFO_MIGRATION_PENDING=%s" % len(pending))

pending.with_context(medical_expiry_allow_missing_shelf_life=True).write(
    {
        "is_storable": True,
        "tracking": "lot",
        "use_expiration_date": True,
    }
)
env.flush_all()

configured = Product.search_count(
    [
        ("id", "in", targets.ids),
        ("is_storable", "=", True),
        ("tracking", "=", "lot"),
        ("use_expiration_date", "=", True),
    ]
)
print("FEFO_MIGRATION_CONFIGURED=%s" % configured)

if os.environ.get("COMMIT_FEFO_MIGRATION") == "1":
    env.cr.commit()
    print("FEFO_MIGRATION_COMMITTED")
else:
    env.cr.rollback()
    print("FEFO_MIGRATION_ROLLED_BACK")
