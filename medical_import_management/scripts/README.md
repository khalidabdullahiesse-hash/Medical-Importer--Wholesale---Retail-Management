# Product cleanup and Kenya PPB catalog

All operations are dry-run-first. No script imports records into Odoo.

Run the cleanup preview in an Odoo shell:

```text
odoo-bin shell -d DATABASE < medical_import_management/scripts/product_cleanup.py
```

After reviewing the output, set `DRY_RUN = False` for the product cleanup.
Orphan categories/attribute values additionally require `CLEAR_ORPHANS = True`.

Refresh and validate the official PPB staging catalog:

```text
python medical_import_management/scripts/fetch_ppb_catalog.py
python medical_import_management/scripts/validate_ppb_catalog.py
```

The validator intentionally blocks loading while PPB-unsourced schedule values
remain blank. Review and source those classifications before any Odoo import.

