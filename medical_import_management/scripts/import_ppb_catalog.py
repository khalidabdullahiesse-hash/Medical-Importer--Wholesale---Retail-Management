"""Import PPB rows whose registration number occurs exactly once.

Default is dry-run. Set MEDICAL_PPB_IMPORT_CONFIRM=IMPORT_UNIQUE to write.
Rows are unsaleable and keep schedule/form blank pending regulatory review.
"""

import csv
import hashlib
import json
import logging
import os
from collections import Counter
from pathlib import Path

DATA = Path("/mnt/extra-addons/medical_import_management/data")
CONFIRMED = os.environ.get("MEDICAL_PPB_IMPORT_CONFIRM") == "IMPORT_UNIQUE"
_logger = logging.getLogger("medical_import_management.ppb_import")

rows = []
for path in sorted(DATA.glob("ppb_registered_products_*.csv")):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows.extend(csv.DictReader(handle))

keys = [row["registration_number"].strip().casefold() for row in rows]
counts = Counter(keys)
unique_rows = [row for row, key in zip(rows, keys) if key and counts[key] == 1]
summary = {"dry_run": not CONFIRMED, "source_rows": len(rows), "unique_rows": len(unique_rows), "created": 0, "existing_skipped": 0, "errors": 0}

if CONFIRMED:
    Product = env["product.template"].sudo().with_context(active_test=False)
    ModelData = env["ir.model.data"].sudo()
    for offset in range(0, len(unique_rows), 500):
        for row in unique_rows[offset:offset + 500]:
            try:
                with env.cr.savepoint():
                    vals = {
                        "name": row["name"],
                        "generic_name": row["generic_name"] or False,
                        "brand_name": row["brand_name"] or False,
                        "dosage_strength": row["dosage_strength"] or False,
                        "dosage_form": False,
                        "registration_number": row["registration_number"],
                        "drug_schedule": False,
                        "registration_authority": "Kenya PPB",
                        "regulatory_classification_reviewed": False,
                        "sale_ok": False,
                        "purchase_ok": True,
                        "medical_notes": row["medical_notes"],
                        "uom_id": env.ref("uom.product_uom_unit").id,
                    }
                    product = Product.search([("registration_number", "=", row["registration_number"])], limit=1)
                    if product:
                        if not ModelData.search_count([("module", "=", "medical_import_management"), ("model", "=", "product.template"), ("res_id", "=", product.id)], limit=1):
                            xml_name = row["id"]
                            if ModelData.search_count([("module", "=", "medical_import_management"), ("name", "=", xml_name)], limit=1):
                                digest = hashlib.sha1(row["registration_number"].encode("utf-8")).hexdigest()[:10]
                                xml_name = "%s_%s" % (xml_name[:110], digest)
                            ModelData.create({"module": "medical_import_management", "name": xml_name, "model": "product.template", "res_id": product.id, "noupdate": False})
                        summary["existing_skipped"] += 1
                    else:
                        product = Product.create(vals)
                        xml_name = row["id"]
                        if ModelData.search_count([("module", "=", "medical_import_management"), ("name", "=", xml_name)], limit=1):
                            digest = hashlib.sha1(row["registration_number"].encode("utf-8")).hexdigest()[:10]
                            xml_name = "%s_%s" % (xml_name[:110], digest)
                        ModelData.create({"module": "medical_import_management", "name": xml_name, "model": "product.template", "res_id": product.id, "noupdate": False})
                        summary["created"] += 1
            except Exception:
                summary["errors"] += 1
                _logger.exception("PPB import failed for registration %s", row["registration_number"])
        env.cr.commit()

print(json.dumps(summary, indent=2))
