# Medical Operation approaches

These addons are alternative implementations and must not be installed together because both
own the `medical.operation` model and the receipt validation policy.

## Approach A: `medical_import_routing`

This addon enables Odoo's native three-step receipt route and labels the quality-control stage
as Medical Operation:

`Vendor -> WH/Input -> WH/Medical Operation -> WH/Stock`

The Shipment and Input-to-Medical-Operation transfers are validated through the normal stock UI.
Completing Input-to-Medical-Operation creates a review. Approval validates the final
Medical-Operation-to-Stock transfer. This is the recommended option
for full stock traceability, location-based reporting, and clear visibility of quarantined stock.

Installing this addon changes every active warehouse to three-step receipts. Review warehouse
configuration before enabling it in a production database.

Manual setup is available under **Inventory -> Configuration -> Warehouses**. Open the warehouse,
set **Incoming Shipments** to **Receive goods in input, then quality, then stock (3 steps)**, and
save. Odoo creates the Input, Quality Control, and Stock stages. Rename the generated
`WH/Quality Control` location to `WH/Medical Operation`, rename its operation type to
`Medical Operation Transfer`, and keep `WH/Stock` as the final destination. The routed addon does
this automatically for active warehouses during installation.

## Approach B: `medical_import_approval_gate`

This addon leaves warehouse routes unchanged. Full vendor-bill payment creates a review linked to
the ordinary incoming receipt, and receipt validation remains blocked until the review is approved.
It is simpler to deploy but provides less location-level visibility of stock awaiting review.

## Lots and expiry

Both approaches retain Odoo's standard tracked-product and `stock.lot` workflow. Lots are assigned
on receipt move lines. The base integration stamps completed receipt lots with `medical_import_id`
and `compliance_status`, while expiration dates remain in the native `stock.lot.expiration_date`.
