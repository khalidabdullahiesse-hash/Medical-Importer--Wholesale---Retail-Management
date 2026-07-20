# Medical Sales Control

This module adds the controlled medical-sales process required by the GlobalHeal
requirements pack.

The Sales app opens on **Sales Home**, a live dashboard for approvals, monthly
sales and margin, credit exposure, invoicing, deliveries, returns, and recent
orders. Every operational card opens its corresponding work queue.

## Go-live setup

1. Back up the production database and filestore.
2. Install or upgrade `medical_base`, `medical_import_management`,
   `medical_import_routing`, `medical_expiry_management`, then
   `medical_sales_control`.
3. In Sales settings, confirm the maximum discount, minimum margin,
   high-value order, and short-expiry thresholds for each company.
4. Assign users to Medical Sales User, Medical Customer Approver, or Medical
   Sales Commercial Approver. The approver roles include the lower-level role.
5. Review every customer and set channel, territory, risk, license information,
   payment terms, and credit limit. Existing customers are activated during the
   first install so current operations are not unexpectedly stopped.
6. Submit and approve new or changed customers before processing their orders.

## UAT checklist

- A draft, blocked, suspended, rejected, inactive, or expired-license customer
  cannot confirm a quotation.
- Discount, low-margin, high-value, over-credit, and short-expiry quotations
  create the correct approval requests.
- A quotation cannot confirm until every required approval is approved.
- Changing an approved quotation line expires the old approvals.
- Credit exposure shows open invoices, overdue invoices, uninvoiced orders, and
  remaining credit.
- Batch prediction uses released, non-expired stock in the selected warehouse.
- Delivery validation blocks quarantine, expired, and non-FEFO batches unless
  the correct override is approved.
- A return must be approved before it can be received into quarantine.
- A stockable-product credit note cannot post without a received approved
  medical return.
- Pending Approvals, Controlled Orders, and Medical Returns are visible under
  Sales > Orders > Medical Sales Control.

## Production acceptance

Run the UAT checklist using one salesperson, one customer approver, and one
commercial approver. Record the order, approval, delivery, return, and credit
note references. Sign off only after Finance, Sales, and Warehouse agree on the
configured thresholds and segregation of duties.
