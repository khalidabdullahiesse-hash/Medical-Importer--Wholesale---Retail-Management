# GlobalHeal Accounting Implementation Plan

## 1. Outcome

Build a controlled Odoo 19 accounting operation for GlobalHeal that connects:

`approved demand -> purchase -> vendor bill -> payment -> import/landed cost -> compliant stock -> approved sale -> delivery -> invoice -> collection -> reconciliation -> close -> management reporting`

The accounting ledger must remain the financial source of truth. Custom modules should add approval, evidence, pharmaceutical traceability, and management visibility without duplicating Odoo's journals, invoices, payments, reconciliation, inventory valuation, or tax engine.

## 2. Review boundary

This plan is based on:

- the GlobalHeal requirement pack;
- all custom module manifests, models, views, security, tests, and deployment files in this repository;
- the bundled Odoo Mates accounting modules;
- read-only inspection of the running `medical_db` configuration and transaction counts.

No business data, code, module state, or accounting configuration was changed during the review.

## 3. Executive findings

### P0 - Resolve before further accounting build

1. **The country and localization baseline is wrong for the requirement.** The requirement is for Ethiopia, while `medical_base/data/kenya_defaults.xml` forces Kenya and KES. The repository also loads a Kenya PPB product catalogue. The live company is Kenya/KES, its fiscal country is United States, and no Ethiopian localization module is installed.
2. **The current database already contains posted entries.** The inspected database contains posted journal entries, vendor bills, and customer invoices. Do not switch fiscal localization in place without an approved migration design. For this development-stage database, the preferred approach is a clean Ethiopian company/database, followed by controlled master/opening-balance migration.
3. **Accounting capability is installed, but not validated as an operating control.** Standard Accounting and all eight bundled Odoo Mates modules are installed. Bank statement lines are zero, lock dates are empty, and there is no saved finance UAT evidence.
4. **The order-to-cash controls are only partially finance-owned.** Delivery-before-invoice, credit exposure, return quarantine, and credit-note linkage exist. A Finance approval stage exists for customer onboarding, but credit override, return approval, and credit-note control are principally assigned to Sales/commercial groups.
5. **There is no purchase request, purchase approval, vendor-bill approval, or payment authorization workflow.** A confirmed PO currently creates an import shipment immediately. Vendor billing/payment is separate, but there is no maker-checker finance gate.
6. **Landed-cost amounts are informational fields only.** Freight, insurance, customs duty, and other landed costs are captured on the shipment, but they are not allocated through `stock.landed.cost` and are not proven to update inventory valuation or cost of goods sold.
7. **There is no complete finance/executive dashboard.** The Sales dashboard exposes receivables and draft invoice counts, but collections, ageing buckets, payable exposure, bank position, cash forecast, tax, inventory valuation, landed-cost variance, close status, and drill-down reconciliation are missing.
8. **Accounting-specific automated tests are absent.** The repository has ten custom test files, but no dedicated tests for localization, vendor-bill approval, payment approval, bank reconciliation, landed-cost posting, period close, finance credit-note approval, or financial dashboard reconciliation.
9. **Several implemented guards are narrower than the business requirement.** The invoice guard blocks a stockable line only when nothing has been delivered; it does not by itself prove that an invoice quantity cannot exceed a partial delivery. Credit exposure for other confirmed orders uses `amount_to_invoice`, which can omit undelivered commitments under delivery-based invoicing. Returns are checked against the original delivery per return record, but prior returns are not deducted, and the credit-note posting guard does not compare refund products, quantities, tax, or amount to the approved return/original invoice.
10. **Finance metrics are calculated in more than one place.** Sales-order exposure and Sales-dashboard receivables use different queries/formulas. Define one company-aware Finance service so order controls, dashboards, statements, and management reports cannot disagree.

### Important third-party module findings

- Treat Odoo Mates as vendored code requiring regression, security, and accounting validation; installation success is not financial sign-off.
- `om_account_accountant` changes core accounting group definitions. Reconfirm the final Accountant, Advisor, Auditor, invoicing, and read-only permissions after every upgrade.
- `om_fiscal_year` has a settings mapping defect: tax, sales, and purchase lock-date fields in `res.config.settings` all point to `company_id.hard_lock_date`. Patch and test it, or use the dedicated lock-date wizard only until corrected.
- `om_recurring_payments` can create and optionally post payments. Keep it disabled from business use until approval, partner type, journal, duplicate prevention, reconciliation, and segregation-of-duties controls are tested.
- The PDF reports use custom SQL/private query helpers. Reconcile every report to native journal items and signed control totals before management or statutory use.

## 4. Current coverage and required change matrix

| Area | Current project coverage | Required change | Priority |
| --- | --- | --- | --- |
| Company/localization | Kenya/KES defaults; US fiscal country in live DB; no `l10n_et` | Create Ethiopian baseline, ETB currency, `l10n_et`, Ethiopian chart/taxes/withholding/report mapping; remove country-forcing defaults | P0 |
| Chart of accounts | Generic accounts exist | Finance-approved Ethiopian chart, account groups, retained earnings, tax, clearing, stock interim, landed-cost and write-off accounts | P0 |
| Journals | Sales, purchase, bank, cash, stock and general journals exist | Define numbering, document types, allowed users, sequence controls, suspense/outstanding accounts and journal-specific approval rules | P0 |
| Customer finance setup | Staged Finance review for customer terms/limit; credit exposure on orders | Separate commercial and Finance authority; Finance owns terms, credit limit, risk, collection owner and override escalation | P0 |
| Sales invoicing | Stockable items must have at least some delivery before invoice creation | Enforce invoice quantity `<=` delivered-not-yet-invoiced quantity at line level, including partial delivery/backorder; add tax invoice rules, proforma policy, invoice sequence, cancellation/reset policy and evidence | P0 |
| Collections | Standard payments and open receivables; follow-up module installed | Receipt controls, collection ownership, payment reference/evidence, allocation, unapplied cash queue, ageing actions and daily reconciliation | P0 |
| Credit notes | Received medical return required for stockable-product credit note, but refund contents are not fully matched to the approved return/original invoice | Add cumulative returned-quantity control; exact product/lot/quantity/tax/value matching; independent Finance approval after return receipt; amount thresholds; reason/evidence; no self-approval; refund/reversal audit | P0 |
| Purchase request/approval | Not implemented | Material request, budget/stock check, approval matrix and controlled RFQ/PO conversion | P0 |
| Vendor bills | Standard vendor bill linked to PO lines | Three-way match policy, duplicate invoice check, tax/withholding validation, Finance review and exception queue | P0 |
| Payments | Standard register-payment flow; payment hook also checks shipment creation | Payment proposal and approval, maker-checker, bank/cash journal restriction, evidence, payment batch/reference and reconciliation | P0 |
| Bank reconciliation | Capability installed; no live statement lines | Statement import/manual upload process, suspense/outstanding accounts, reconciliation models, daily ownership and unreconciled-item SLA | P0 |
| Inventory valuation/COGS | Standard stock accounting available; no signed configuration evidence | Configure automated valuation and accounts by product category; test receipt, delivery, return, write-off, FX and period cut-off entries | P0 |
| Landed cost | Shipment stores freight/duty/insurance/other cost totals | Create/post `stock.landed.cost`, link bills and shipment, allocate by approved basis, reconcile to customs/import evidence | P0 |
| Period close | Fiscal-year module installed; lock dates empty | Close checklist, tax/sales/purchase/hard locks, reopen authority, reconciliation sign-offs and audit evidence | P0 |
| Financial reports | Community PDF reports installed | Trial balance, general ledger, partner ledger, aged AR/AP, P&L, balance sheet, tax, cash/bank books reconciled to ledger | P0 |
| Finance dashboard | Partial AR figures in Sales dashboard | New Finance and Executive dashboards with drill-down and company-aware read-only security | P0 |
| Audit/security | Chatter and some company rules | Journal/entry deletion restrictions, posted-entry reset/cancel rules, approval history, sequence-gap review, access review and exception reports | P0 |
| Budget | Odoo Mates budget installed | Use only after analytic structure and budget ownership are approved; integrate material requests with budget availability | P1 |
| Assets | Odoo Mates assets installed | Configure only if in scope; define capitalization, depreciation, disposal and register reconciliation | P1 |
| Supplier credit/Islamic finance | Reference field on shipment only | Controlled financing/supplier-credit register, schedules, authority, documents and accounting treatment approved by Finance/adviser | P1 |
| Multi-currency | Shipment currency supported | Define ETB base, supplier currencies, exchange-rate source, realized/unrealized FX, payment differences and revaluation process | P1 |

## 5. Recommended module architecture

### Keep as financial source of truth

- Odoo `account`
- Odoo `purchase`, `purchase_stock`, `sale_management`, `sale_stock`, and `stock`
- Odoo 19 Ethiopian localization `l10n_et`

### Retain after validation

- `accounting_pdf_reports` for supplementary print reports
- `om_account_followup` for collection follow-up
- `om_fiscal_year` only after the lock-date defect is fixed and tested

### Enable only when the business scope is signed

- `om_account_asset`
- `om_account_budget`
- `om_recurring_payments`
- `om_account_daily_reports`
- the umbrella `om_account_accountant` application

### Add one custom control module

Create `globalheal_finance_control` depending on `account`, `purchase_stock`, `sale_stock`, `stock_landed_cost`, `medical_import_management`, `medical_sales_control`, and `medical_crm`.

It should contain:

- Finance roles and company-aware record rules;
- typed Finance approvals for credit overrides, vendor bills, payments, credit notes, adjustments, write-offs, landed costs, and financing arrangements;
- threshold configuration by company, document type, amount, currency, and risk;
- supplier invoice duplicate/evidence/three-way-match controls;
- payment proposal and maker-checker controls;
- credit-note Finance approval integrated with `medical.sale.return`;
- shipment-to-landed-cost integration;
- collection owner, promise-to-pay, dispute, and follow-up queues;
- Finance dashboard service and drill-down actions;
- deletion/reset/reopen guards and exception reporting;
- dedicated automated tests.

Use explicit relational fields for each controlled document. Do not build a second journal, invoice, payment, or reconciliation ledger.

## 6. Target workflows

### 6.1 Customer credit setup and sale approval

1. Sales creates the customer and commercial data.
2. Compliance validates license and regulatory evidence.
3. Finance sets payment term, credit limit, risk class, collection owner, tax position, and receivable account policy.
4. CFO/executive approval is required above the configured credit threshold.
5. Only an approved customer can receive a quotation/order.
6. Order confirmation recalculates open receivables, overdue balances, uninvoiced confirmed orders, and the current order.
7. Discount/margin/high-value exceptions route to Commercial; credit exceptions route to Finance/CFO; short-expiry/FEFO exceptions retain their compliance/commercial route.
8. Editing controlled fields expires the relevant approvals.

**Result:** approved customer exposure with distinct commercial and Finance authority.

### 6.2 Customer invoice to collection

1. Warehouse validates compliant FEFO delivery and captures proof of delivery.
2. Odoo creates an invoice only for delivered quantities.
3. Finance reviews customer, tax, quantity, price, payment term, invoice date, supporting delivery, and sequence.
4. Finance posts the tax invoice; receivable and revenue/tax entries are created.
5. Collections records the bank/cash receipt with external reference and evidence.
6. Payment is posted to the approved journal and allocated to invoices.
7. Bank statement line is imported/entered and reconciled to the payment.
8. Unapplied receipts, short payments, overpayments, disputes, and overdue invoices remain in owned exception queues.
9. Customer exposure and ageing update from ledger data, not from a parallel table.

**Result:** delivery, invoice, receivable, receipt, and bank reconciliation remain traceably linked.

### 6.3 Medical return and credit note

1. Sales raises a return against a completed delivery, product, lot, and quantity.
2. Commercial approver approves the commercial return decision.
3. Warehouse receives the goods into quarantine and records condition/evidence.
4. Quality/compliance decides resale, rejection, destruction, or supplier claim.
5. Finance prepares the credit note linked to the return and original invoice.
6. A Finance approver reviews amount, tax, reason, received quantity, disposition, and prior credits.
7. Only then may the credit note post.
8. Odoo reconciles the credit note against the invoice or approved refund/payment.

**Result:** no credit note from a commercial approval alone and no stock correction without financial correction linkage.

### 6.4 Procure to pay

1. Requester creates a material request with item, quantity, need date, cost center/analytic account, justification, and attachment.
2. System checks on-hand, incoming, demand, reorder position, budget, and duplicate/open requests.
3. Department/budget owner approves; Procurement converts approved lines to RFQ.
4. Purchase approval follows company/value/category thresholds; requester cannot approve their own exception.
5. PO confirmation creates the import/logistics record and expected receipt, but does not authorize payment.
6. Vendor bill is captured against PO lines and checked for duplicate number, supplier, tax/withholding, quantities, prices, and evidence.
7. Finance resolves three-way-match exceptions and approves the bill.
8. Payment proposal selects due approved bills; maker prepares, checker approves, authorized user posts/releases.
9. Bank reconciliation proves settlement.

**Result:** purchase authority, liability recognition, and cash release are separated.

### 6.5 Import and landed cost

1. Link freight, duty, insurance, clearing, and other cost vendor bills to the import shipment.
2. Build one or more landed-cost records for the received valuation pickings.
3. Finance/Logistics validates allocation basis: value, quantity, weight, volume, or approved custom split.
4. Finance approves and posts landed cost only after required receipts and cost documents exist.
5. Reconcile shipment estimate, vendor/customs documents, posted landed cost, inventory valuation, and payable totals.
6. Report variance by shipment, product, batch, supplier, and cost type.

**Result:** landed cost changes inventory value and future COGS instead of remaining an informational shipment total.

### 6.6 Bank reconciliation and daily cash control

1. Import or enter each bank statement with immutable external reference.
2. Match customer receipts, supplier payments, bank fees, transfers, FX differences, and approved adjustments.
3. Use suspense/outstanding accounts for unmatched items.
4. Assign every exception to an owner and due date.
5. A Finance reviewer signs the daily reconciliation; old unmatched items escalate.
6. Cash journals require daily count, cashier sign-off, supervisor sign-off, and deposit reconciliation.

**Result:** recorded payments and real bank/cash movement agree daily.

### 6.7 Month-end and year-end close

1. Freeze the transaction cut-off timetable.
2. Complete bank/cash reconciliations.
3. Reconcile AR, AP, unapplied cash, advances, taxes/withholding, stock valuation/interim accounts, landed costs, returns, write-offs, payroll/other interfaces, assets, and FX.
4. Review sequence gaps, draft entries, backdated documents, negative stock, inventory exceptions, and unapproved transactions.
5. Post approved accruals, depreciation, revaluation, provisions, and corrections.
6. Finance Manager reviews the trial balance and schedules; CFO approves the close.
7. Apply sales, purchase, tax, and hard lock dates according to the approved calendar.
8. Reopening requires CFO authority, reason, evidence, and a logged re-close.
9. Publish signed management reports and dashboard snapshot.

**Result:** each period is reproducible, reconciled, locked, and audit-ready.

## 7. Roles and segregation of duties

| Role | May initiate | May approve/post | Must not do |
| --- | --- | --- | --- |
| Salesperson | Customer/order/return request | None of their own exceptions | Change Finance-owned limit/terms; approve own order/return |
| Commercial approver | Price, discount, margin, high-value decisions | Commercial exceptions | Approve Finance credit override or credit note alone |
| Compliance reviewer | License, batch, expiry, release/disposition | Compliance decisions | Post accounting entries |
| Procurement user | Material request/RFQ/PO | Normal transactions within explicit authority | Approve own threshold exception; release payment |
| AP accountant | Vendor bill and payment proposal | Post approved bills if policy permits | Approve/release own payment |
| AR/collections user | Invoice preparation, receipt allocation, follow-up | Post within assigned policy | Approve own credit note or journal adjustment |
| Finance Manager | Finance approvals and reconciliation review | Bills, credit notes, adjustments, close steps within threshold | Create and approve the same high-risk transaction |
| CFO | High-value credit/payment/write-off/financing/close | Threshold exceptions and period close | Routine data entry where it weakens review independence |
| Executive/Board viewer | None | Read-only review | Create, edit, post, delete, or approve transactions |
| System administrator | Technical configuration | No business approval by default | Act as routine accountant or approver |

## 8. Delivery phases

### Phase 0 - Decisions and clean baseline (3-5 working days)

- Confirm legal entity, Ethiopian operating address, ETB functional currency, tax registration, fiscal year, reporting language, branch/company design, inventory valuation policy, and accounting basis.
- Decide whether the current development data is discarded, migrated as opening data, or retained in a separate archive.
- Freeze use of Kenya defaults and define the Ethiopian regulatory/product-master migration strategy.
- Approve module selection and ownership.

**Exit gate:** signed accounting design and migration decision.

### Phase 1 - Ethiopian accounting foundation (5-8 working days)

- Create clean database/company before posting entries.
- Install/configure `l10n_et` and verify chart, VAT, withholding, regional data, journals, sequences, taxes, fiscal positions, currencies and payment methods.
- Configure valuation, stock interim, COGS, landed-cost, write-off and FX accounts.
- Patch/validate fiscal-year lock-date behavior.
- Build the Finance role matrix.

**Exit gate:** Finance signs configuration workbook and sample journal entries.

### Phase 2 - Finance controls (10-15 working days)

- Implement `globalheal_finance_control`.
- Add credit, bill, payment, credit-note, adjustment, write-off, landed-cost and financing approvals.
- Implement material request/purchase approval dependency or integrate with its owning module.
- Add evidence, threshold, activity, chatter, expiry-on-edit, no-self-approval, deletion/reset and exception controls.

**Exit gate:** automated tests pass and each approval has positive/negative role tests.

### Phase 3 - Reconciliation, reporting and dashboards (5-8 working days)

- Configure bank statement flow and reconciliation models.
- Configure follow-up/collection ownership and ageing actions.
- Build Finance and Executive dashboards with drill-down.
- Validate all Odoo Mates reports against ledger control totals.

**Exit gate:** dashboards and reports reconcile to signed test balances.

### Phase 4 - Migration, UAT, close rehearsal and cutover (7-10 working days)

- Clean/migrate customers, suppliers, products, accounts, opening trial balance, open AR/AP, bank, stock by batch/cost, and approved open documents.
- Run full quote-to-cash, procure-to-pay, import/landed-cost, return/credit-note, reconciliation, and month-close scenarios.
- Train by role; capture signed evidence.
- Rehearse backup, restore, cutover, rollback, close, and support.

**Exit gate:** no open P0 defect; stock and financial balances reconcile; CFO signs go-live.

## 9. Mandatory automated tests

1. Ethiopian localization and company/fiscal-country consistency.
2. Journal, tax, sequence, payment term, and account configuration smoke tests.
3. Customer Finance approval and expiry after controlled-field edits.
4. Credit exposure including open invoices and other confirmed uninvoiced orders.
5. Separate routing of commercial versus Finance approvals.
6. Delivered-quantity invoice constraint, including partial delivery/backorder.
7. Return quantity/lot validation and quarantine receipt.
8. Credit note blocked until Finance approval and received return.
9. Duplicate vendor bill and three-way-match exception tests.
10. Payment maker-checker, no-self-approval, journal restriction, and duplicate protection.
11. Bank statement reconciliation and stale exception ageing.
12. Landed-cost allocation, valuation layers, accounting entry, and COGS impact.
13. Inventory write-off/disposal approval and accounting linkage.
14. Lock-date enforcement and authorized reopen/re-close.
15. Multi-company access and read-only CFO/Board views.
16. Dashboard/report values reconciled to ledger queries.
17. Upgrade tests for every selected Odoo Mates module.

## 10. Go-live acceptance criteria

- Company country, fiscal country, currency, localization package and tax registration all agree with the approved Ethiopian legal entity.
- Trial balance, opening AR/AP, bank, tax, inventory valuation, and opening stock by batch reconcile to signed migration totals.
- No user can approve their own controlled credit, bill, payment, credit note, write-off, or material threshold exception.
- Every posted customer invoice traces to compliant delivered quantities.
- Every posted stockable-product credit note traces to an approved return, quarantine receipt, Finance decision, and original invoice.
- Every supplier payment traces to an approved bill/payment proposal and bank reconciliation.
- Landed costs reconcile to supplier/customs evidence and stock valuation.
- Ageing, statements, customer exposure, payable position, bank position, P&L, balance sheet, tax, and cash-flow views reconcile to journal items.
- Sales, purchase, tax and hard locks work as designed; reopen actions are restricted and logged.
- CFO/Board users are read-only and company-aware.
- All P0 tests and role-based UAT scenarios have signed evidence.

## 11. Immediate next actions

1. Stop treating the existing Kenya/US-mixed `medical_db` as the target accounting baseline.
2. Obtain Finance confirmation of the Ethiopian legal/tax setup and migration approach.
3. Remove `kenya_defaults.xml` from automatic production installation; replace it with environment/company configuration.
4. Create a clean Ethiopian test database and install `l10n_et` before any posted entries.
5. Select the minimum Odoo Mates modules and disable business use of unvalidated optional functions.
6. Fix the fiscal lock-date settings mapping.
7. Design and build `globalheal_finance_control` beginning with credit-note, vendor-bill, payment, landed-cost, and period-close controls.
8. Add accounting tests before configuring management dashboards.
