"""Dry-run-first product cleanup for execution in an Odoo shell.

Usage:
    odoo-bin shell -d DATABASE < medical_import_management/scripts/product_cleanup.py

Change DRY_RUN only after reviewing the printed dry-run summary.  Orphan cleanup
also requires CLEAR_ORPHANS=True as a separate, explicit confirmation.
"""

import logging
import os


DRY_RUN = os.environ.get("MEDICAL_PRODUCT_CLEANUP_CONFIRM") != "DELETE_AND_ARCHIVE"
CLEAR_ORPHANS = False
_logger = logging.getLogger("medical_import_management.product_cleanup")


def _is_referenced(product):
    """Return whether a variant is referenced by a protected business record."""
    checks = (
        ("stock.move", "product_id"),
        ("sale.order.line", "product_id"),
        ("purchase.order.line", "product_id"),
        ("account.move.line", "product_id"),
        ("pos.order.line", "product_id"),
    )
    return any(
        env[model].sudo().search_count([(field, "=", product.id)], limit=1)
        for model, field in checks
        if model in env
    )


summary = {"archived": 0, "deleted": 0, "skipped_with_errors": 0}
exclude_authority = os.environ.get("MEDICAL_CLEANUP_EXCLUDE_AUTHORITY")
domain = [("registration_authority", "!=", exclude_authority)] if exclude_authority else []
templates = env["product.template"].sudo().with_context(active_test=False).search(domain)

for template in templates:
    try:
        # Checking every variant covers both product.product references and the
        # parent product.template that would be removed by template.unlink().
        referenced = any(_is_referenced(p) for p in template.product_variant_ids)
        if referenced:
            if not DRY_RUN:
                template.write({"active": False})
            summary["archived"] += 1
        else:
            if not DRY_RUN:
                # A savepoint ensures one failed unlink cannot poison the txn.
                with env.cr.savepoint():
                    template.unlink()
            summary["deleted"] += 1
    except Exception as exc:
        summary["skipped_with_errors"] += 1
        _logger.exception("Product cleanup failed for template %s: %s", template.id, exc)


orphan_summary = {"categories": 0, "attribute_values": 0}
if CLEAR_ORPHANS:
    categories = env["product.category"].sudo().search([]).filtered(
        lambda c: not env["product.template"].sudo().with_context(active_test=False).search_count(
            [("categ_id", "=", c.id)], limit=1
        )
        and not c.child_id
    )
    values = env["product.attribute.value"].sudo().search([]).filtered(
        lambda v: not env["product.template.attribute.value"].sudo().search_count(
            [("product_attribute_value_id", "=", v.id)], limit=1
        )
    )
    orphan_summary = {"categories": len(categories), "attribute_values": len(values)}
    if not DRY_RUN:
        for records in (categories, values):
            for record in records:
                try:
                    with env.cr.savepoint():
                        record.unlink()
                except Exception as exc:
                    summary["skipped_with_errors"] += 1
                    _logger.exception("Orphan cleanup failed for %s,%s: %s", record._name, record.id, exc)

_logger.info("Product cleanup dry_run=%s summary=%s orphan_candidates=%s", DRY_RUN, summary, orphan_summary)
if not DRY_RUN:
    env.cr.commit()
print({"dry_run": DRY_RUN, **summary, "orphan_candidates": orphan_summary})
