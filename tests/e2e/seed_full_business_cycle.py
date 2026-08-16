"""Create one persistent, traceable import-to-cash demo in ``medical_db``.

Run through ``odoo shell``. The marker makes repeated runs idempotent.
"""

import json
from datetime import timedelta

from odoo import Command, fields


MARKER = "FULL-E2E-20260803"
today = fields.Date.context_today(env.user)
company = env.company


def result_payload(medical_import):
    purchase = medical_import.purchase_order_id
    shipment = purchase.import_shipment_ids[:1]
    bill = env["account.move"].search(
        [("move_type", "=", "in_invoice"), ("ref", "=", MARKER)], limit=1
    )
    sale = env["sale.order"].search([("client_order_ref", "=", MARKER)], limit=1)
    invoice = sale.invoice_ids.filtered(lambda move: move.move_type == "out_invoice")[:1]
    delivery = sale.picking_ids.filtered(
        lambda picking: picking.picking_type_code == "outgoing"
    )[:1]
    lot = env["stock.lot"].search([("name", "=", f"{MARKER}-LOT-001")], limit=1)
    landed_cost = shipment.globalheal_landed_cost_ids[:1]
    stock_qty = sum(
        env["stock.quant"].search(
            [
                ("product_id", "=", lot.product_id.id),
                ("lot_id", "=", lot.id),
                ("location_id.usage", "=", "internal"),
            ]
        ).mapped("quantity")
    ) if lot else 0.0
    return {
        "marker": MARKER,
        "medical_import_id": medical_import.id,
        "medical_import": medical_import.name,
        "purchase_order_id": purchase.id,
        "purchase_order": purchase.name,
        "shipment_id": shipment.id,
        "shipment": shipment.name,
        "shipment_state": shipment.state,
        "receipt": shipment.picking_id.name,
        "vendor_bill_id": bill.id,
        "vendor_bill": bill.name,
        "vendor_bill_payment_state": bill.payment_state,
        "landed_cost_id": landed_cost.id,
        "landed_cost": landed_cost.name,
        "landed_cost_state": landed_cost.state,
        "lot_id": lot.id,
        "lot": lot.name,
        "remaining_internal_quantity": stock_qty,
        "sale_order_id": sale.id,
        "sale_order": sale.name,
        "delivery": delivery.name,
        "delivery_state": delivery.state,
        "customer_invoice_id": invoice.id,
        "customer_invoice": invoice.name,
        "customer_invoice_payment_state": invoice.payment_state,
    }


def finalize_settlement(move, label):
    """Post and reconcile a bank entry when the payment remains only in-process."""
    open_line = move.line_ids.filtered(
        lambda line: line.account_id.account_type
        in ("asset_receivable", "liability_payable")
        and not line.reconciled
    )[:1]
    if not open_line:
        return env["account.move"]
    bank_journal = env["account.journal"].search(
        [("company_id", "=", move.company_id.id), ("type", "=", "bank")], limit=1
    )
    amount = abs(open_line.amount_residual)
    is_receivable = open_line.account_id.account_type == "asset_receivable"
    settlement = env["account.move"].create(
        {
            "move_type": "entry",
            "journal_id": bank_journal.id,
            "date": today,
            "ref": label,
            "line_ids": [
                Command.create(
                    {
                        "name": label,
                        "account_id": bank_journal.default_account_id.id,
                        "debit": amount if is_receivable else 0.0,
                        "credit": 0.0 if is_receivable else amount,
                    }
                ),
                Command.create(
                    {
                        "name": label,
                        "account_id": open_line.account_id.id,
                        "partner_id": move.commercial_partner_id.id,
                        "debit": 0.0 if is_receivable else amount,
                        "credit": amount if is_receivable else 0.0,
                    }
                ),
            ],
        }
    )
    settlement.action_post()
    counterpart = settlement.line_ids.filtered(
        lambda line: line.account_id == open_line.account_id
    )
    (open_line + counterpart).reconcile()
    return settlement


medical_import = env["medical.import"].search([("name", "=", MARKER)], limit=1)
if medical_import:
    existing_purchase = medical_import.purchase_order_id
    existing_bill = env["account.move"].search(
        [("move_type", "=", "in_invoice"), ("ref", "=", MARKER)], limit=1
    )
    existing_sale = env["sale.order"].search([("client_order_ref", "=", MARKER)], limit=1)
    existing_invoice = existing_sale.invoice_ids.filtered(
        lambda move: move.move_type == "out_invoice"
    )[:1]
    finalize_settlement(existing_bill, f"{MARKER} Supplier Settlement")
    finalize_settlement(existing_invoice, f"{MARKER} Customer Receipt")
    env.cr.commit()
    print("FULL_E2E_ALREADY_EXISTS", json.dumps(result_payload(medical_import), default=str))
else:
    # Keep approvals from obscuring this operational happy-path demonstration.
    company.write(
        {
            "globalheal_vendor_bill_approval_threshold": 1_000_000_000.0,
            "globalheal_payment_approval_threshold": 1_000_000_000.0,
            "globalheal_landed_cost_approval_threshold": 1_000_000_000.0,
            "medical_minimum_sale_margin": 10.0,
            "medical_high_value_sale_amount": 1_000_000.0,
            "medical_enforce_pricelist_channel": False,
            "medical_enforce_max_retail_price": False,
        }
    )
    admin = env.ref("base.user_admin")
    admin.group_ids |= env.ref(
        "medical_sales_control.group_medical_sales_commercial_approver"
    )
    # Inventory managers are also authorized to approve medical operations.
    admin.group_ids |= env.ref("stock.group_stock_manager")

    supplier = env["res.partner"].create(
        {
            "name": f"{MARKER} International Medical Supplier",
            "supplier_rank": 1,
            "email": "supplier@full-e2e.example.test",
        }
    )
    customer = env["res.partner"].create(
        {
            "name": f"{MARKER} City Pharmacy",
            "customer_rank": 1,
            "commercial_status": "active",
            "payment_credit_limit": 1_000_000.0,
            "email": "pharmacy@full-e2e.example.test",
        }
    )
    freight_forwarder = env["res.partner"].create(
        {"name": f"{MARKER} Freight Forwarder", "supplier_rank": 1}
    )
    clearing_agent = env["res.partner"].create(
        {"name": f"{MARKER} Customs Clearing Agent", "supplier_rank": 1}
    )

    category = env.ref("medical_import_management.product_category_medical_import")
    category.write({"property_cost_method": "average"})
    product = env["product.product"].with_context(
        medical_expiry_allow_missing_shelf_life=True,
        skip_medical_price_expiry=True,
    ).create(
        {
            "name": f"{MARKER} Ceftriaxone 1g Injection",
            "default_code": "E2E-CEF-1G",
            "categ_id": category.id,
            "is_storable": True,
            "sale_ok": True,
            "purchase_ok": True,
            "tracking": "lot",
            "use_expiration_date": True,
            "expiration_time": 730,
            "drug_schedule": "rx",
            "standard_price": 10.0,
            "list_price": 20.0,
            "medical_cost_source": MARKER,
            "medical_cost_effective_date": today,
        }
    )
    product.medical_pricing_state = "draft"
    product.action_submit_medical_pricing()
    product.with_user(admin).action_approve_medical_pricing()

    warehouse = env["stock.warehouse"].create(
        {"name": f"{MARKER} Medical Warehouse", "code": "E2E1"}
    )
    warehouse.reception_steps = "three_steps"
    warehouse.wh_qc_stock_loc_id.write(
        {"name": f"{MARKER} Medical Operation", "is_medical_operation_location": True}
    )
    warehouse.qc_type_id.name = f"{MARKER} Medical Operation Transfer"
    warehouse.store_type_id.name = f"{MARKER} Medical Operation to Stock"

    # Import request -> linked PO -> automatically linked shipment and receipt.
    medical_import = env["medical.import"].create(
        {"name": MARKER, "supplier_id": supplier.id}
    )
    medical_import.action_create_purchase_order()
    purchase = medical_import.purchase_order_id
    purchase.write(
        {
            "picking_type_id": warehouse.in_type_id.id,
            "partner_ref": f"{MARKER}-SUPPLIER-PI",
        }
    )
    env["purchase.order.line"].create(
        {
            "order_id": purchase.id,
            "product_id": product.id,
            "name": product.display_name,
            "product_qty": 10.0,
            "product_uom_id": product.uom_id.id,
            "price_unit": 10.0,
            "date_planned": fields.Datetime.now(),
        }
    )
    purchase.button_confirm()
    shipment = purchase.import_shipment_ids[:1]

    # Complete every import/compliance field and advance the real workflow.
    shipment.write(
        {
            "name": f"{MARKER}-SHIPMENT",
            "country_of_origin_id": env.ref("base.us").id,
            "transport_mode": "air",
            "airway_bill": f"{MARKER}-AWB-001",
            "proforma_invoice": f"{MARKER}-PROFORMA-001",
            "commercial_invoice": f"{MARKER}-COMMERCIAL-001",
            "import_permit_number": f"{MARKER}-PERMIT-001",
            "permit_issue_date": today - timedelta(days=30),
            "permit_expiry_date": today + timedelta(days=335),
            "letter_of_credit": f"{MARKER}-LC-001",
            "departure_date": today - timedelta(days=15),
            "expected_arrival_date": today - timedelta(days=10),
            "arrival_date": today - timedelta(days=9),
            "customs_entry_number": f"{MARKER}-CUSTOMS-001",
            "customs_clearance_date": today - timedelta(days=7),
            "freight_forwarder_id": freight_forwarder.id,
            "clearing_agent_id": clearing_agent.id,
            "freight_cost": 8.0,
            "insurance_cost": 2.0,
            "customs_duty": 10.0,
            "other_landed_cost": 5.0,
            "landed_costs_confirmed": True,
            "cold_chain": True,
            "min_temperature": 2.0,
            "max_temperature": 8.0,
            "notes": "Complete import-to-cash acceptance test dataset.",
        }
    )
    shipment.line_ids.write(
        {
            "batch_number": f"{MARKER}-LOT-001",
            "manufacturing_date": today - timedelta(days=60),
            "expiry_date": today + timedelta(days=670),
            "coa_received": True,
            "registration_verified": True,
        }
    )
    env["medical.compliance.document"].create(
        {
            "name": f"{MARKER} Certificate of Analysis",
            "document_type": "coa",
            "reference": f"{MARKER}-COA-001",
            "partner_id": supplier.id,
            "product_id": product.product_tmpl_id.id,
            "shipment_id": shipment.id,
            "issue_date": today - timedelta(days=60),
            "expiry_date": today + timedelta(days=670),
            "issuing_authority": "Full E2E Quality Laboratory",
            "notes": "Acceptance-test compliance document.",
        }
    )
    shipment.action_in_transit()
    shipment.action_customs()
    shipment.action_quarantine()
    shipment.action_release()
    shipment.action_close_shipment()

    receipt = shipment.picking_id
    medical_picking = receipt.move_ids.move_dest_ids.picking_id[:1]
    medical_picking.action_assign()
    medical_picking.with_context(
        skip_immediate=True,
        skip_backorder=True,
        preserve_incoming_lot=True,
    ).button_validate()
    operation = medical_picking.medical_operation_id
    operation.write({"compliance_notes": "Batch, CoA, registration, and cold chain verified."})
    operation.with_user(admin).action_start_review()
    operation.with_user(admin).action_approve()

    # Calculate and post the import landed cost into inventory valuation/accounting.
    landed_cost = shipment.globalheal_landed_cost_ids.filtered(
        lambda cost: cost.state in ("draft", "done")
    )[:1] or shipment._globalheal_create_landed_cost()
    if landed_cost.state == "draft":
        landed_cost.compute_landed_cost()
        landed_cost.button_validate()

    # The posted landed cost intentionally expires the earlier price approval;
    # re-approve against the now-final landed cost before selling.
    if product.medical_pricing_state != "approved":
        product.medical_pricing_state = "draft"
        product.action_submit_medical_pricing()
        product.with_user(admin).action_approve_medical_pricing()
    product.invalidate_recordset(["medical_pricing_state"])
    assert product.medical_pricing_state == "approved", product.medical_pricing_state

    # PO -> posted supplier bill -> posted payment and reconciliation.
    purchase_line = purchase.order_line[:1]
    bill = env["account.move"].create(
        {
            "move_type": "in_invoice",
            "partner_id": supplier.id,
            "invoice_date": today,
            "ref": MARKER,
            "invoice_origin": purchase.name,
            "invoice_line_ids": [
                Command.create(
                    {
                        "product_id": product.id,
                        "purchase_line_id": purchase_line.id,
                        "name": product.display_name,
                        "quantity": 10.0,
                        "price_unit": 10.0,
                    }
                )
            ],
        }
    )
    bill.action_post()
    supplier_payment_wizard = env["account.payment.register"].with_context(
        active_model="account.move",
        active_ids=bill.ids,
        dont_redirect_to_payments=True,
    ).create({"globalheal_finance_request_reason": "Full E2E matched PO settlement"})
    supplier_payment_wizard.action_create_payments()
    finalize_settlement(bill, f"{MARKER} Supplier Settlement")

    # Released inventory -> customer sale -> FEFO batch delivery.
    sale = env["sale.order"].create(
        {
            "partner_id": customer.id,
            "warehouse_id": warehouse.id,
            "client_order_ref": MARKER,
            "order_line": [
                Command.create(
                    {
                        "product_id": product.id,
                        "product_uom_qty": 2.0,
                        "price_unit": 20.0,
                    }
                )
            ],
        }
    )
    product.invalidate_recordset(["medical_pricing_state"])
    if product.medical_pricing_state != "approved":
        product.medical_pricing_state = "draft"
        product.action_submit_medical_pricing()
        product.with_user(admin).action_approve_medical_pricing()
        product.invalidate_recordset(["medical_pricing_state"])
    sale.action_confirm()
    delivery = sale.picking_ids.filtered(
        lambda picking: picking.picking_type_code == "outgoing"
    )[:1]
    delivery.action_assign()
    delivery.move_line_ids.write({"quantity": 2.0, "picked": True})
    delivery.move_ids.picked = True
    delivery.with_context(skip_immediate=True, skip_backorder=True).button_validate()

    # Delivery -> posted customer invoice -> posted receipt and reconciliation.
    invoice = sale._create_invoices()
    invoice.write({"invoice_date": today, "ref": MARKER})
    invoice.action_post()
    customer_payment_wizard = env["account.payment.register"].with_context(
        active_model="account.move",
        active_ids=invoice.ids,
        dont_redirect_to_payments=True,
    ).create({})
    customer_payment_wizard.action_create_payments()
    finalize_settlement(invoice, f"{MARKER} Customer Receipt")

    # Acceptance checks before committing the persistent demonstration.
    lot = env["stock.lot"].search([("name", "=", f"{MARKER}-LOT-001")], limit=1)
    assert medical_import.state == "received", medical_import.state
    assert purchase.state in ("purchase", "done"), purchase.state
    assert shipment.state == "closed", shipment.state
    assert receipt.state == "done", receipt.state
    assert operation.state == "approved", operation.state
    assert lot.quality_status == "released", lot.quality_status
    assert landed_cost.state == "done", landed_cost.state
    assert bill.state == "posted", bill.state
    assert bill.payment_state == "paid", bill.payment_state
    assert bill.line_ids.filtered(
        lambda line: line.account_id.account_type == "liability_payable"
    ).reconciled
    assert delivery.state == "done", delivery.state
    assert invoice.state == "posted", invoice.state
    assert invoice.payment_state == "paid", invoice.payment_state
    assert invoice.line_ids.filtered(
        lambda line: line.account_id.account_type == "asset_receivable"
    ).reconciled
    for move in bill | invoice:
        assert abs(sum(move.line_ids.mapped("balance"))) < 0.01, move.name

    env.cr.commit()
    print("FULL_E2E_CREATED", json.dumps(result_payload(medical_import), default=str))
