"""Fetch PPB's public register and produce source-exact Odoo CSV batches.

This script only writes staging CSVs. It never connects to Odoo or imports data.
Schedule and therapeutic classification are deliberately left blank because the
public register does not provide them; validate_ppb_catalog.py blocks loading.
"""

import csv
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://prims.pharmacyboardkenya.org/ajax/public?fetch=all_ph_ectd_r"
SOURCE = "https://prims.pharmacyboardkenya.org/pharma_register_r_public/"
OUT = Path(__file__).resolve().parents[1] / "data"
CHUNK_SIZE = 500


def _get(start=0, length=500):
    query = urllib.parse.urlencode({"draw": 1, "start": start, "length": length})
    req = urllib.request.Request(API + "&" + query, headers={"User-Agent": "Odoo medical catalog importer/1.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def _slug(value):
    value = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return value[:72] or "unnamed"


def _clean(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()


def main():
    first = _get(0, 1)
    total = int(first["recordsFiltered"])
    rows = []
    for start in range(0, total, CHUNK_SIZE):
        rows.extend(_get(start, min(CHUNK_SIZE, total - start))["data"])

    headers = [
        "id", "name", "generic_name", "brand_name", "dosage_strength",
        "dosage_form", "registration_number", "drug_schedule",
        "manufacturer_id/id", "uom_id/id", "medical_notes",
        "registration_authority", "regulatory_classification_reviewed", "sale_ok", "purchase_ok",
    ]
    seen_ids = {}
    mapped = []
    for raw in rows:
        reg, trade, inn, dosage, pack, app_type, app_path, locality, reg_date, ltr, mah, status = map(_clean, raw[:12])
        base = "drug_%s" % _slug(reg or "%s_%s" % (trade, dosage))
        seen_ids[base] = seen_ids.get(base, 0) + 1
        xmlid = base if seen_ids[base] == 1 else "%s_%s" % (base, seen_ids[base])
        flags = "UNSOURCED: dosage_form, drug_schedule, therapeutic_class; PPB source status: %s" % status
        mapped.append({
            "id": xmlid,
            "name": trade or inn,
            "generic_name": inn,
            "brand_name": trade,
            "dosage_strength": dosage,
            "dosage_form": "",
            "registration_number": reg,
            "drug_schedule": "",
            "manufacturer_id/id": "",
            "uom_id/id": "uom.product_uom_unit",
            "medical_notes": "%s; MAH/manufacturer text: %s; pack: %s; source: %s" % (flags, mah, pack, SOURCE),
            "registration_authority": "Kenya PPB",
            "regulatory_classification_reviewed": "False",
            "sale_ok": "False",
            "purchase_ok": "True",
        })

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("ppb_registered_products_*.csv"):
        old.unlink()
    for index, start in enumerate(range(0, len(mapped), CHUNK_SIZE), 1):
        path = OUT / ("ppb_registered_products_%03d.csv" % index)
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            writer.writerows(mapped[start:start + CHUNK_SIZE])
    print(json.dumps({"dry_run": True, "source_records": total, "csv_records": len(mapped), "chunks": (len(mapped) + 499) // 500}))


if __name__ == "__main__":
    sys.exit(main())
