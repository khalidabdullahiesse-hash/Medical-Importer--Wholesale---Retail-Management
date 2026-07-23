# GlobalHeal Full Operating Workflow

## 1. Purpose and scope

This is the operating workflow for the recommended routed profile:

`medical import -> purchase -> supplier accounting -> receipt -> medical review -> inventory -> pricing -> sale -> delivery -> customer accounting -> reconciliation`

The routed profile uses `medical_import_routing`. Do not install
`medical_import_approval_gate` in the same database because it is an alternative
receipt-control design.

## 2. End-to-end workflow

```mermaid
flowchart TD
    A["Medical import request: Draft"] --> B["Create purchase order"]
    B --> C["Confirm purchase order"]
    C --> D["Import shipment created and receipt linked"]
    C --> E["Vendor bill entered and matched to PO"]
    E --> F{"Finance approval required?"}
    F -- Yes --> G["Submit reason and independent Finance approval"]
    F -- No --> H["Post vendor bill"]
    G --> H
    H --> I["Register supplier payment"]
    I --> J{"Payment approval required?"}
    J -- Yes --> K["Independent Finance or CFO approval"]
    J -- No --> L["Post and reconcile payment"]
    K --> L

    D --> M["Receive Supplier to Input with lot and expiry"]
    M --> N["Transfer Input to Medical Operation"]
    N --> O{"Compliance decision"}
    O -- Reject --> P["Lot rejected; stock remains unavailable"]
    O -- Approve --> Q["Compliance approved and lot released"]
    Q --> R["Transfer Medical Operation to Stock"]

    R --> S["Set landed cost and proposed selling price"]
    S --> T["Submit product pricing approval"]
    T --> U["Commercial approver approves pricing"]
    U --> V["Create quotation for active customer"]
    V --> W{"Commercial exception?"}
    W -- Yes --> X["Approve discount, margin, credit, value, expiry, MRP, or FEFO exception"]
    W -- No --> Y["Confirm sales order"]
    X --> Y
    Y --> Z["Reserve earliest eligible released lot using FEFO"]
    Z --> AA["Validate customer delivery"]
    AA --> AB["Create invoice for delivered quantity only"]
    AB --> AC["Post customer invoice"]
    AC --> AD["Register customer receipt"]
    AD --> AE["Reconcile receivable"]
    AE --> AF["Review Finance dashboard and close controls"]

    M -. optional import costs .-> LC1["Create landed cost from shipment"]
    LC1 --> LC2["Compute allocation"]
    LC2 --> LC3["Finance approval"]
    LC3 --> LC4["Validate landed cost and update product cost"]
    LC4 --> S
```

## 3. Roles and responsibilities

| Role | Main responsibility | Cannot bypass |
| --- | --- | --- |
| Import/Purchase Officer | Create the medical import, PO, shipment details, supplier and product quantities | Finance approval, medical release, commercial approval |
| Accounts Payable Maker | Enter and match vendor bills; prepare supplier payments and evidence | Own approval; posting above configured thresholds |
| Finance Approver | Review vendor bills, outgoing payments, landed costs and credit notes | Approving their own request |
| CFO | Approve finance items exceeding the CFO threshold | Missing evidence or invalid underlying document |
| Warehouse Receiver | Receive exact quantity, lot/batch and expiry details | Moving unapproved medical stock into saleable Stock |
| Medical Compliance Reviewer | Review documents and batch, then approve or reject | Releasing expired/rejected/insufficiently documented batches |
| Pricing/Commercial Approver | Approve cost-based product pricing and sales exceptions | Missing landed-cost source or non-positive cost |
| Salesperson | Quote approved customers using eligible products and stock | Customer, credit, pricing, FEFO and delivery controls |
| Accounts Receivable | Post valid invoices, register receipts and reconcile customers | Invoicing more than delivered quantity |
| Finance Manager | Review dashboard, ageing, unreconciled items and period close | Unresolved approval and reconciliation exceptions |

## 4. Detailed operating procedure

### A. Medical import and purchase

1. Create a **Medical Import** with a unique reference and approved supplier.
2. Select **Create Purchase Order**. The import changes from `draft` to `ordered`.
3. Add the products, quantities, unit prices, taxes and planned delivery dates.
4. Confirm the PO. The system creates the receipt and one linked import shipment.
5. Maintain shipment stages as evidence progresses:
   `draft -> in_transit -> customs -> quarantine -> released -> closed`.
6. A shipment can close only after it is released and its linked receipt is done.

Control: one PO has one canonical import shipment; the shipment products and
quantities must match the PO unless a recorded manual override is enabled.

### B. Vendor bill and supplier payment

1. Create the vendor bill from/matched to the PO lines.
2. Verify supplier, invoice reference, quantities, price, tax, currency and due date.
3. Enter the Finance approval reason and submit when the configured threshold applies.
4. A different Finance Approver approves; CFO authority is required above the CFO threshold.
5. Post the approved bill.
6. Use **Register Payment**, enter payment evidence/reason, and submit the outgoing
   payment for approval when required.
7. After approval, post the payment. The system reconciles the source payable lines.

Control: changing financially sensitive draft content expires the prior approval
and requires resubmission. An unapproved outgoing payment stays draft.

### C. Receipt, medical review and stock release

1. Receive the shipment through the configured three-step warehouse route:
   `Supplier -> Input -> Medical Operation -> Stock`.
2. Capture the real lot/batch number and expiration date during the receipt.
3. Validate `Supplier -> Input`, then `Input -> Medical Operation`.
4. The system creates one pending Medical Operation review for the transfer.
5. The reviewer starts the review and checks import documents, product, batch,
   expiry, quantity and compliance evidence.
6. On approval, the system:

   - marks compliance `approved`;
   - marks the batch quality `released`;
   - records the releasing user/date;
   - validates `Medical Operation -> Stock`.

7. On rejection, the system marks both compliance and quality `rejected` and
   prevents the batch from reaching saleable stock.

Control: stock is not available for a customer delivery until medical approval
has completed the final transfer.

### D. Landed cost and pricing

1. After the import receipt is complete, record freight, insurance, customs duty
   and other import costs on the shipment.
2. Create the linked Odoo landed cost and compute its allocation.
3. Enter a Finance reason, submit, approve independently, and validate the landed cost.
4. Confirm the product has a positive cost and an auditable landed-cost source.
5. Apply the required markup or enter the proposed selling price.
6. Submit product pricing and obtain Commercial approval.

Control: a cost or price change expires previously approved pricing. A stockable
product with missing landed cost or unapproved pricing cannot be sold.

### E. Customer sale and delivery

1. Use an `active` customer with current commercial documents and approved terms.
2. Create the quotation using the correct warehouse and customer/channel pricelist.
3. The system checks stock, approved pricing, landed cost, margin, discount, credit
   exposure, order value, MRP, expiry and FEFO rules.
4. If an exception exists, record a reason and submit the generated approval items.
5. A Commercial Approver decides all current items. Rejected items must be corrected
   or deliberately reconsidered before confirmation.
6. Confirm the sale only when no approval is required or all current approvals are approved.
7. The delivery reserves the earliest-expiring eligible **released** lot (FEFO).
8. Warehouse staff verify product, quantity, lot and customer before validating delivery.

Control: editing controlled order values after approval expires the affected decision.
Rejected, recalled, quarantined or expired batches are not eligible for delivery.

### F. Customer invoice, receipt and reconciliation

1. Create the invoice only after delivery.
2. The invoiced stock quantity must not exceed delivered, not-yet-invoiced quantity.
3. Verify taxes, payment terms, fiscal position, customer and delivery references.
4. Post the invoice.
5. Register the customer receipt with its bank/cash reference and evidence.
6. Reconcile the receipt against the customer receivable.
7. Review residual balances and aged receivables on the Finance dashboard.

Control: customer credit notes use the approved return/credit-note process and
Finance approval when the configured threshold applies.

## 5. Accounting checkpoints

| Event | Required accounting result |
| --- | --- |
| Vendor bill posted | Expense/inventory or interim debit; supplier payable credit |
| Supplier payment posted | Supplier payable cleared; bank/outstanding account credited |
| Import landed cost validated | Allocated inventory value updated; landed-cost journal balanced |
| Stock receipt/delivery | Stock valuation and COGS entries follow the configured Odoo product-category valuation policy |
| Customer invoice posted | Customer receivable debit; revenue and tax credits |
| Customer receipt posted | Bank/outstanding debit; customer receivable cleared |
| Reconciliation complete | Source payable/receivable lines reconciled with zero intended residual |

Every posted journal entry must balance. Finance must investigate draft payments,
unreconciled payable/receivable lines, expired approvals, negative stock, and
quarantined quantities appearing in saleable locations.

## 6. Exception workflow

| Exception | Required action |
| --- | --- |
| Finance approval rejected | Correct the source document or cancel it; do not post |
| Approved financial document changed | Approval becomes expired; resubmit with a new reason |
| Medical review rejected | Retain stock outside saleable Stock and follow return/destruction procedure |
| Missing/invalid expiry | Correct documented batch data; do not release or deliver |
| Partial receipt | Process received quantity and maintain the backorder with its own lot evidence |
| Sales approval rejected | Correct price/quantity/terms or submit a documented reconsideration |
| Insufficient released stock | Wait for release/replenishment or reduce the order; never use quarantine stock |
| Customer return | Approve return, receive into controlled location, inspect, then decide restock/reject |
| Credit note | Link to valid return/original invoice and obtain Finance approval when required |
| Payment not reconciled | Keep it in the daily reconciliation queue until allocated or investigated |

## 7. Daily control checklist

- Review pending and expired Finance approvals.
- Review pending Medical Operations and aged quarantine stock.
- Review products with expired pricing or missing cost sources.
- Review pending Sales approvals, blocked customers and credit exposure.
- Reconcile supplier payments and customer receipts.
- Review aged receivables, aged payables and overdue items.
- Review unreconciled bank/outstanding accounts.
- Confirm posted journals are balanced and investigate exceptions.
- Review near-expiry, expired, rejected and recalled batches.

## 8. Workflow acceptance test

The automated acceptance test is implemented in `globalheal_system_test`. Run it
only against a disposable database:

```powershell
docker compose run --rm odoo odoo -d globalheal_full_system_test -i globalheal_system_test --test-enable --test-tags /globalheal_system_test --stop-after-init --without-demo
```

The scenario proves the connected document chain, approvals, batch release, FEFO
delivery, invoicing, payments, reconciliation, journal balance and dashboard contract.

