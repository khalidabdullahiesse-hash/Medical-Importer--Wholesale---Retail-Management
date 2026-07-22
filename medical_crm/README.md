# Medical CRM

`medical_crm` adds the controlled prospect-to-approved-customer workflow from
the GlobalHeal requirement pack.

## Workflow

1. Sales qualifies an Odoo CRM opportunity.
2. **Create Customer Onboarding** creates a draft customer without allowing a
   sale.
3. Sales submits the customer for staged Sales, Compliance, Finance, and (for
   high-risk customers) Executive review.
4. Final approval assigns a customer code and activates the customer.
5. Existing `medical_sales_control` rules continue to block unapproved,
   suspended, blocked, inactive, rejected, or expired-license customers.

## Go-live setup

1. Create Sales Territories under CRM > Configuration > Sales Territories.
2. Assign users to Medical CRM User and the appropriate reviewer groups.
3. Review customer types, territories, TINs, licenses, payment terms,
   price lists, credit limits, and risk categories.
4. Test the full opportunity-to-order flow with separate users for every
   approval stage.

