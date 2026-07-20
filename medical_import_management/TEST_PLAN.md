# Payment → Shipment → Inventory manual QA

The automated suite is in `tests/test_shipment_workflow.py`. Use this checklist for
functional verification in an Odoo browser session:

- [ ] Create and confirm a purchase order, create its vendor bill, and register a
  payment. Confirm that one draft shipment appears automatically in **Medical
  Operations → Import Management → Import Shipments**.
- [ ] Open the shipment and verify that its Purchase Order and Receipt refer to the
  confirmed PO and Odoo-generated incoming picking.
- [ ] Progress through Draft, In Transit, Customs Clearance, Quality Quarantine,
  and Released. Confirm that the status bar highlights one stage at a time.
- [ ] At Released, click **Close**. Confirm that the linked receipt becomes Done,
  the shipment becomes Closed, and the product's on-hand quantity increases under
  **Inventory → Reporting → Stock** (or the applicable physical-inventory view).
- [ ] Attempt to close a shipment before Released and confirm that Odoo displays
  “Only a released shipment can be closed.”
- [ ] Attempt to close a released shipment without a Receipt and confirm that Odoo
  asks for a linked receipt.
- [ ] Validate a receipt outside the shipment first, then close its released
  shipment. Confirm that no additional stock is posted.
- [ ] Pay two bills linked to the same PO and confirm that only one shipment exists.
- [ ] Cancel a PO after shipment creation and confirm the chosen behavior: the
  draft shipment remains linked for audit purposes and is not auto-cancelled.

Current decisions: shipments start in Draft; paid and In Payment are the only
creation states; closing forces a full receipt; partial receipts are not supported;
and Released must be closed explicitly rather than through Next Stage.
