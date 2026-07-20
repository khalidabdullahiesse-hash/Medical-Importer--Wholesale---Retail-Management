"""Validate PPB CSV batches before any Odoo load (read-only)."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def main():
    files = sorted(DATA.glob("ppb_registered_products_*.csv"))
    rows = []
    for path in files:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows.extend(csv.DictReader(handle))
    registrations = [r["registration_number"].strip().casefold() for r in rows if r["registration_number"].strip()]
    counts = Counter(registrations)
    duplicates = sorted(k for k, count in counts.items() if count > 1)
    missing_registration = sum(not r["registration_number"].strip() for r in rows)
    missing_schedule = sum(not r["drug_schedule"].strip() for r in rows)
    missing_form = sum(not r["dosage_form"].strip() for r in rows)
    result = {
        "dry_run": True,
        "files": len(files),
        "records": len(rows),
        "duplicate_ppb_registration_numbers": len(duplicates),
        "duplicate_examples": duplicates[:20],
        "records_with_duplicated_registration": sum(counts[k] for k in duplicates),
        "unique_registration_records": sum(count == 1 for count in counts.values()),
        "missing_registration_number": missing_registration,
        "missing_drug_schedule": missing_schedule,
        "missing_dosage_form": missing_form,
        "load_allowed": not duplicates and not missing_registration and not missing_schedule,
    }
    print(json.dumps(result, indent=2))
    return 0 if result["load_allowed"] else 2


if __name__ == "__main__":
    sys.exit(main())
