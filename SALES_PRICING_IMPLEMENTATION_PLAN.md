# Sales Pricing Implementation Plan

## 1. Objective

Implement a controlled, profitable, and auditable sales-pricing process for
wholesale, retail, institutional, and government/NGO customers in Odoo 19.
Prices must be based on a reliable landed cost, respect any configured Maximum
Retail Price (MRP), support quantity and channel pricing, and use approval gates
when a quotation falls below the permitted margin or exceeds the permitted
discount.

## 2. Pricing policy

### 2.1 Source cost

The pricing cost of a product must be its current landed unit cost, including:

- Supplier purchase price
- Freight and insurance
- Customs duty and import taxes that cannot be recovered
- Clearing, handling, and other directly attributable import costs
- Currency conversion at the approved transaction rate

Odoo's product cost (`standard_price`) should be updated only from an approved
receipt/landed-cost process. A quotation must retain a cost snapshot so a later
cost update does not change the historical margin shown for that quotation.

### 2.2 Core formulas

Use margin, rather than markup, as the primary profitability control:

```text
Floor price before tax = Landed unit cost / (1 - Minimum margin %)
Gross profit           = Net selling price before tax - Landed unit cost
Margin %               = Gross profit / Net selling price before tax * 100
Discount %             = (Pricelist price - Net selling price) / Pricelist price * 100
```

Example: if landed cost is KES 850 and the minimum margin is 15%, the minimum
normal selling price is KES 1,000 before tax.

### 2.3 Price hierarchy

Odoo should resolve a quotation price in this order:

1. Approved contract or tender price for the customer and product
2. Customer-specific pricelist rule
3. Channel and quantity rule
4. Promotional or short-expiry rule, when explicitly allowed
5. Default retail/list price

The system must then apply the margin floor and MRP controls. A more specific
commercial rule may propose a lower price, but it must not silently bypass an
approval requirement.

## 3. Pricelists

Create the following KES pricelists, with tax display configured consistently
with Finance policy:

| Pricelist | Intended customers | Pricing approach |
|---|---|---|
| Retail | Walk-in and retail customers | Default list price; highest standard margin |
| Pharmacy | Licensed pharmacies/retailers | Moderate channel discount with quantity breaks |
| Wholesale | Licensed wholesalers/distributors | Lower price with larger minimum quantities |
| Institutional | Hospitals, clinics, and laboratories | Contract or negotiated price with validity dates |
| Government / NGO | Approved tenders and framework agreements | Fixed customer/product price, validity, and committed quantity |
| Short Expiry | Specifically approved clearance sales | Lot/expiry-driven discount and mandatory approval |

Each approved customer must have one default pricelist that matches
`sales_channel`. Salespeople may not freely substitute a less expensive
pricelist; a mismatch must either be blocked or sent for commercial approval.

## 4. Product pricing data

Add or formalize these product-level fields:

- Current landed unit cost
- Cost effective date and source receipt/import shipment
- Recommended retail price
- Maximum Retail Price (`max_retail_price`, already present)
- Minimum margin percentage, with a company default fallback
- Pricing category or therapeutic pricing group
- Pack/stock-unit conversion used for both cost and price
- Price review date and status: Draft, Pending, Approved, Expired

The existing seeded products have zero sale prices and indicative costs. They
must not be released for production selling until Finance replaces the
indicative costs and the Commercial Manager approves their sale prices.

## 5. Sales quotation behavior

When a salesperson selects a customer and product, Odoo should:

1. Select the customer's approved pricelist automatically.
2. Calculate the unit price from customer, product, quantity, date, and UoM.
3. Display the price source, landed-cost snapshot, gross profit, and margin to
   authorized users.
4. Warn or block if the sale price is zero, the cost is missing/zero, the price
   rule has expired, or the UoM conversion is incomplete.
5. Compare the net unit price with the product MRP where MRP is applicable.
6. Recalculate controls after any change to product, quantity, UoM, price,
   discount, customer, pricelist, or tax.
7. Expire previous approval when a commercially sensitive value changes.

## 6. Controls and approvals

Retain the controls already implemented in `medical_sales_control`:

- Discount above 10% requires approval.
- Order margin below 15% requires approval.
- Order value above KES 100,000 requires approval.
- A sale exceeding the customer's credit limit requires approval.
- Stock with 90 days or less to expiry requires approval.

Treat these values as initial configuration, not permanent business policy.
Finance and Sales must approve the final thresholds before go-live.

Add the following pricing controls:

- Block a normal quotation line priced at zero or below zero.
- Block confirmation when landed cost is missing or zero, except for an
  explicitly approved free-of-charge line type.
- Require approval when the net price is below the computed product floor.
- Block a retail price above a positive MRP unless an authorized regulatory
  exception is recorded.
- Require a reason for all manual price or discount overrides.
- Keep price/cost/threshold snapshots on each approval for a complete audit
  trail.
- Limit cost and margin visibility to Finance and commercial approvers.

Recommended approval matrix:

| Condition | Salesperson | Sales Manager | Commercial/Finance Approver |
|---|---:|---:|---:|
| Within price and margin policy | Confirm | Not needed | Not needed |
| Discount above configured limit | Request | Review | Approve/reject |
| Margin below configured floor | Request | Review | Approve/reject |
| Contract/tender price creation | No | Propose | Approve and activate |
| MRP exception or free-of-charge line | No | Request | Approve/reject |
| Short-expiry clearance price | Request | Review | Approve with lot/expiry evidence |

## 7. Short-expiry pricing

Expiry discounts should not be ordinary product pricelist discounts because
the correct price depends on the allocated lot. Implement expiry bands as
configurable company policy, for example:

| Remaining shelf life | Normal action |
|---|---|
| More than 180 days | Standard channel price |
| 91-180 days | Optional controlled promotion |
| 31-90 days | Commercial approval required |
| 30 days or less | Block by default; exceptional approval only |

The quotation and delivery must reference the same approved lot. FEFO or lot
changes that alter the expiry band must recalculate the price control and expire
the approval.

## 8. Taxes, currency, and rounding

- Finance must classify every product's sales tax before it is sellable.
- Margin must always use the untaxed net selling price and company-currency
  landed cost.
- Foreign-currency quotations must store the exchange rate/date used for the
  margin test.
- Configure one rounding rule for quotation unit prices and totals; do not use
  display rounding to determine approval thresholds.
- Printed quotations must state whether displayed prices include or exclude tax.

## 9. Reporting

Extend the existing Sales Home dashboard with:

- Revenue, gross profit, and margin by product, category, customer, channel,
  salesperson, and territory
- Actual selling price versus list/pricelist price
- Discount leakage and manual override count
- Sales below floor, approved low-margin sales, and rejected overrides
- Products with missing/zero cost or missing approved sale price
- Pricelists and contract prices approaching expiry
- Short-expiry sales, discounts, and avoided write-off value
- Price realization trend and top/bottom margin products

## 10. Implementation phases

### Phase 1 - Business decisions and data cleanup

- Finance confirms the landed-cost source, tax treatment, currency handling,
  minimum margins, MRP policy, and rounding.
- Sales confirms channels, quantity tiers, contract rules, and approval owners.
- Replace indicative costs and zero prices for products intended for go-live.
- Normalize product UoMs and pack conversions.

**Exit:** a signed pricing matrix and clean pilot product/customer dataset.

### Phase 2 - Odoo configuration

- Enable and configure advanced pricelists, discounts, and multiple UoMs.
- Create the six pricelists and assign customer defaults by sales channel.
- Load approved base prices, quantity breaks, contract prices, start dates, and
  end dates.
- Confirm the existing company thresholds.

**Exit:** Odoo produces the expected price for the approved pricing matrix.

### Phase 3 - Custom development

- Add price-source, cost-snapshot, price-floor, review-status, and override-reason
  data.
- Enforce missing-cost, zero-price, pricelist mismatch, floor-price, and MRP
  controls.
- Add price approval/version workflow and expiry-based pricing.
- Extend the dashboard and audit reports.

**Exit:** automated tests pass for every pricing and approval path.

### Phase 4 - UAT and migration

- Test retail, pharmacy, wholesale, institutional, tender, foreign-currency,
  short-expiry, return, and credit-note scenarios.
- Reconcile sample quotation margins manually with Finance.
- Import production pricelists and customer assignments.
- Train salespeople, approvers, Finance, and administrators.

**Exit:** Finance and Sales sign off on results and access controls.

### Phase 5 - Go-live and review

- Back up the database and deploy during a controlled window.
- Run daily exception reports during the first two weeks.
- Review margin, discount leakage, pricing errors, and approval turnaround after
  30 days.
- Review landed costs and active pricelists monthly, or immediately after a
  material supplier or exchange-rate change.

## 11. Acceptance criteria

- The same customer, product, quantity, UoM, date, and currency always produce
  the same explainable starting price.
- A salesperson cannot confirm a normal line with missing cost or a zero price.
- Channel and customer pricelists are selected and validated automatically.
- Margin is calculated from the untaxed net price and the captured landed cost.
- Discounts and margins crossing configured limits create the correct approval.
- A retail price cannot exceed an applicable positive MRP without an approved
  exception.
- Changing a price-sensitive quotation value invalidates its prior approval.
- Expired contract prices cannot be used for a new quotation.
- Authorized reports reconcile to quotation/order lines and preserve the audit
  trail.

## 12. Recommended delivery order

Start with retail, pharmacy, and wholesale pricing for a controlled pilot set of
products. Add institutional/tender contracts next, then lot-specific
short-expiry pricing. This order establishes reliable cost, UoM, tax, and margin
data before introducing the most exceptional pricing paths.
