# Purchase and Medical Operation Workflow

Reviewed against the Odoo 19 custom modules on 21 July 2026.

## Recommended operating model

Use `medical_import_routing` as the single receipt-control addon. Do not install
it together with `medical_import_approval_gate`. The routed model gives the
clearest audit trail and keeps medicine outside saleable stock until medical
review is complete:

`Vendor -> WH/Input -> WH/Medical Operation -> WH/Stock`

## Current implemented workflow

```mermaid
flowchart TD
    A[Create Medical Import and select supplier] --> B[Create RFQ / Purchase Order]
    B --> C[Add regulated products, quantities, prices and expected dates]
    C --> D{Purchase approved?}
    D -- No --> C
    D -- Yes --> E[Confirm Purchase Order]
    E --> F[Odoo creates receipt, routed transfers, and one Import Shipment]
    F --> G[Create, post, and pay vendor bill separately]
    F --> K[Shipment Draft]
    K --> L[In Transit: shipping and cold-chain details]
    L --> M[Customs: permit, entry and landed-cost details]
    M --> N[Quality Quarantine: batch, manufacture and expiry details]
    N --> O[Shipment Released]
    O --> P[Close Shipment]
    P --> Q[Validate Vendor to Input receipt; create/link lots]
    Q --> R[Shipment Closed; Medical Import marked Received]
    R --> S[Warehouse validates Input to Medical Operation transfer]
    S --> T[System creates pending Medical Operation]
    T --> U[Compliance reviewer starts review]
    U --> V{Review decision}
    V -- Reject with reason --> W[Lot rejected; stock remains in Medical Operation]
    V -- Approve --> X[System validates Medical Operation to Stock transfer]
    X --> Y[Stock available in WH/Stock]
    Y --> Z[Sales uses released, unexpired lots and FEFO]
```

## Verified automatic shipment behavior

Tested on 21 July 2026 in disposable database
`medical_auto_confirm_test_20260721_v2` with `medical_base`,
`medical_import_management`, `medical_import_routing`, and
`medical_expiry_management` installed. Odoo completed 40 post-install workflow
tests with 0 failures and 0 errors.

The import shipment is created automatically when the Purchase Order is
confirmed, before vendor billing or payment:

1. Sending an RFQ does not create an Import Shipment.
2. Confirming the Purchase Order creates the Odoo incoming receipt, routed
   internal transfers, and exactly one draft Import Shipment.
3. The shipment is available immediately; no vendor bill or payment is needed.
4. The automation copies the vendor, Purchase Order products, quantities,
   prices, units of measure, Purchase Order link, and existing incoming receipt
   into the shipment.
5. The logistics team can immediately enter shipping, customs, cold-chain,
   batch, and expiry information.
6. A unique Purchase Order constraint and an existing-shipment check prevent
   duplicate shipments. The payment hook remains only as an idempotent fallback
   for older confirmed orders that do not yet have a shipment.

The following conditions intentionally do not create a shipment:

- Creating or sending an RFQ without confirming the Purchase Order.
- Saving a Purchase Order in draft state.
- Cancelling an RFQ before confirmation.

## Step-by-step operating procedure

1. **Create Medical Import:** Open Medical Operations -> Import Management and
   create a Medical Import with the approved supplier.
2. **Create Purchase Order:** Use Create Purchase Order, add the products,
   quantities, prices, and expected dates, then confirm the Purchase Order.
   Odoo immediately creates the linked draft Import Shipment.
3. **Check routed transfers:** Confirm Odoo created Vendor -> Input, Input ->
   Medical Operation, and Medical Operation -> Stock transfers.
4. **Open the Import Shipment:** Open the shipment linked to the confirmed
   Purchase Order; billing and payment are not prerequisites.
5. **Process finance separately:** Create, post, and pay the vendor bill according
   to the agreed supplier terms. These steps do not create another shipment.
6. **Complete shipping stage:** Record transport mode, country of origin,
   AWB/Bill of Lading, freight forwarder, departure date, expected arrival,
   cold-chain range, and supporting documents; advance to In Transit.
7. **Complete customs stage:** Record permit and customs references, arrival and
   clearance dates, clearing agent, duty, freight, insurance, and other landed
   costs; advance to Customs Clearance.
8. **Complete quarantine intake:** Enter the actual batch number, manufacture or
   issue date, expiry date, received quantity, CoA, registration verification,
   and temperature-excursion evidence; advance to Quality Quarantine.
9. **Mark ready and close shipment:** Advance to Released and select Close. Odoo
   validates Vendor -> Input, creates or links the lots, marks the shipment
   Closed, and marks the Medical Import physically Received.
10. **Move to Medical Operation:** The warehouse validates Input -> Medical
    Operation. Odoo automatically creates one pending Medical Operation for the
    transfer.
11. **Perform compliance review:** The assigned reviewer selects Start Review,
    checks batch, expiry, CoA, registration, temperature, documents, and records
    findings in Compliance Notes.
12. **Approve or reject:** Approval automatically validates Medical Operation ->
    Stock. Rejection requires a reason, marks the affected lots rejected, and
    keeps the stock outside saleable inventory.
13. **Sell using FEFO:** Only released, valid, non-expired stock in WH/Stock may
    be reserved and delivered; the earliest valid expiry is selected first.

## Responsibility and control points

| Stage | Primary role | Required evidence / system control | Result |
| --- | --- | --- | --- |
| Supplier and product setup | Procurement / Regulatory | Approved supplier; medical product registration, tracking and storage settings | Master data ready |
| RFQ and PO | Procurement | Product, quantity, price, expected date and commercial approval | Confirmed PO and draft Import Shipment |
| Vendor bill and payment | Finance | Posted vendor bill and payment state | Supplier liability and payment recorded separately |
| Shipping | Logistics | Transport mode, AWB/Bill of Lading, origin, forwarder, dates and cold-chain range | Shipment moves to In Transit |
| Customs | Import / Regulatory | Import permit, customs entry, clearance date and landed costs | Shipment moves to Customs Clearance |
| Batch intake | Warehouse / Quality | Batch number, manufacture date, expiry date, quantity, CoA and registration verification | Shipment moves to Quality Quarantine |
| Initial receipt | Warehouse | Shipment must be Released; receipt cannot be validated directly from Inventory | Goods move Vendor to Input |
| Medical operation | Compliance reviewer | Batch/expiry/document review, notes, reviewer identity and decision | Approve or reject |
| Final release | System / Warehouse | Only an approved Medical Operation may validate the final transfer | Goods move to WH/Stock |
| Sale and delivery | Sales / Warehouse | Customer controls, released quality status, valid expiry and FEFO | Controlled delivery |

## Recommended target workflow

The business labels should distinguish customs/import clearance from medical
release. The shipment should describe logistics progress; the Medical Operation
should own the compliance release decision.

```mermaid
flowchart LR
    subgraph Procurement
        A[Medical import request] --> B[Confirm approved PO]
    end
    subgraph Finance
        B --> C[Posted vendor bill]
        C --> D[Payment confirmed]
    end
    subgraph Logistics
        B --> E[Automatic Import Shipment]
        E --> F[In transit]
        F --> G[Customs cleared]
        G --> H[Inbound receipt to Input]
    end
    subgraph Quality
        H --> I[Medical Operation quarantine]
        I --> J{Compliance decision}
        J -- Reject --> K[Rejected / return / disposal]
        J -- Approve --> L[Release lot and transfer to Stock]
    end
    subgraph Commercial
        L --> M[FEFO reservation]
        M --> N[Approved sale and delivery]
    end
```

Recommended status ownership:

| Record | Statuses |
| --- | --- |
| Purchase Order | RFQ -> Sent -> Purchase Order -> Locked/Done or Cancelled |
| Import Shipment | Draft -> In Transit -> Customs Clearance -> Ready for Intake -> Received/Closed |
| Medical Operation | Pending -> In Review -> Approved or Rejected |
| Lot quality | Quarantine -> Released or Rejected/Recalled |
| Medical Import | Draft -> Ordered -> Physically Received -> Compliance Released |

## Review findings

1. **Shipment `Released` currently occurs before medical approval.** Closing the
   shipment validates the first routed receipt only, while final stock release
   happens later in the Medical Operation. Rename this shipment stage to
   `Customs Cleared` or `Ready for Intake`, and reserve `Released` for the
   compliance decision.

2. **Lot status has two competing fields.** `quality_status` controls sales,
   while `compliance_status` is updated by the medical operation. Approval does
   not currently synchronize both fields. Use one canonical release decision or
   update both atomically when the operation is approved/rejected.

3. **Healthy expiry can release quality too early.** Incoming receipt expiry
   logic calls `action_release()` for healthy lots before the routed Medical
   Operation is approved. Expiry acceptance and compliance approval should be
   separate gates; a healthy expiry must not by itself release a lot for sale.

4. **The alternative approval-gate addon has weaker authorization.** Its
   approve/reject actions do not enforce a dedicated compliance-reviewer group.
   If that addon is retained, apply the same role check used by the routed addon.

5. **The top-level Medical Import becomes `Received` at the first incoming
   transfer.** In the routed model this means Vendor to Input, not final release
   to Stock. Add a distinct `Compliance Released` state or make the wording clear
   on dashboards and reports.

6. **Stage advancement mainly changes status.** Add explicit validation before
   each transition for required permit, customs, cold-chain, batch, expiry, CoA
   and registration fields. Record an authorized override with a reason when a
   required item is intentionally waived.

## Acceptance criteria

- A medical receipt cannot enter Input before its import shipment is ready.
- A lot cannot enter WH/Stock before a Medical Compliance Reviewer approves it.
- Approval sets both the operation and every affected lot to the released state
  in the same transaction.
- Rejection records a mandatory reason, keeps stock outside WH/Stock, and marks
  all affected lots rejected.
- Batch, manufacture date, expiry date, CoA and registration verification are
  mandatory when configured for the product.
- Temperature excursions and insufficient remaining shelf life block release or
  require a logged, role-restricted override.
- Partial receipts and backorders create traceable review records for only the
  quantities and lots actually received.
- Sales and delivery can reserve only released, non-expired stock, using FEFO.
- `medical_import_routing` and `medical_import_approval_gate` cannot coexist.
