"""Apply expiry quarantine routing to completed direct receipts.

Run with::

    odoo shell -d DATABASE < scripts/migrate_expiry_quarantine.py
"""

pickings = env["stock.picking"].search(  # noqa: F821
    [
        ("state", "=", "done"),
        ("picking_type_code", "=", "incoming"),
    ]
)
before = env["stock.picking"].search_count(  # noqa: F821
    [("origin", "like", "Expiry quarantine:")]
)
unlinked_transfers = env["stock.picking"].search(  # noqa: F821
    [
        ("origin", "like", "Expiry quarantine:"),
        ("expiry_quarantine_source_id", "=", False),
    ]
)
for transfer in unlinked_transfers:
    receipt_name = transfer.origin.partition(":")[2].strip()
    source = env["stock.picking"].search(  # noqa: F821
        [("name", "=", receipt_name), ("company_id", "=", transfer.company_id.id)],
        limit=1,
    )
    if source:
        transfer.expiry_quarantine_source_id = source
pickings._route_expiry_issues()
after = env["stock.picking"].search_count(  # noqa: F821
    [("origin", "like", "Expiry quarantine:")]
)
env.cr.commit()  # noqa: F821
print("Reviewed receipts:", len(pickings))
print("Quarantine transfers created:", after - before)
