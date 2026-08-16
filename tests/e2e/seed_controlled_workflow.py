"""Persistent acceptance test for the controlled import-to-cash workflow."""

import json
from datetime import timedelta

from odoo import Command, fields


MARKER = "CONTROL-E2E-20260803"
REJECT_MARKER = f"{MARKER}-REJECT"
today = fields.Date.context_today(env.user)
company = env.company


def get_or_create_user(login, name, group_xmlids):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    if user:
        return user
    return env["res.users"].create(
        {
            "name": name,
            "login": login,
            "email": f"{login}@example.test",
            "company_id": company.id,
            "company_ids": [Command.set([company.id])],
            "group_ids": [
                Command.set([env.ref(xmlid).id for xmlid in group_xmlids])
            ],
        }
    )


def create_product(name, code):
    category = env.ref("medical_import_management.product_category_medical_import")
    category.write({"property_cost_method": "average"})
    product = env["product.product"].with_context(
        medical_expiry_allow_missing_shelf_life=True,
        skip_medical_price_expiry=True,
    ).create(
        {
            "name": name,
            "default_code": code,
            "categ_id": category.id,
            "is_storable": True,
            "sale_ok": True,
            "purchase_ok": True,
            "tracking": "lot",
            "use_expiration_date": True,
            "expiration_time": 730,
            "drug_schedule": "rx",
            "standard_price": 10.0,
            "list_price": 15.0,
            "medical_cost_source": MARKER,
            "medical_cost_effective_date": today,
        }
    )
    product.medical_pricing_state = "draft"
    product.action_submit_medical_pricing()
    product.with_user(commercial_approver).sudo().action_approve_medical_pricing()
    return product


def create_import_purchase(marker, supplier, product, warehouse, quantity):
    medical_import = env["medical.import"].create(
        {"name": marker, "supplier_id": supplier.id}
    )
    medical_import.action_create_purchase_order()
    purchase = medical_import.purchase_order_id
    purchase.write(
        {
            "picking_type_id": warehouse.in_type_id.id,
            "partner_ref": f"{marker}-SUPPLIER-REF",
        }
    )
    env["purchase.order.line"].create(
        {
            "order_id": purchase.id,
            "product_id": product.id,
            "name": product.display_name,
            "product_qty": quantity,
            "product_uom_id": product.uom_id.id,
            "price_unit": 10.0,
            "date_planned": fields.Datetime.now(),
        }
    )
    purchase.button_confirm()
    return medical_import, purchase, purchase.import_shipment_ids[:1]


def complete_shipment_data(shipment, marker, lot_name, expiry_days, costs=True):
    supplier = shipment.supplier_id
    forwarder = env["res.partner"].create(
        {"name": f"{marker} Freight Forwarder", "supplier_rank": 1}
    )
    clearing = env["res.partner"].create(
        {"name": f"{marker} Clearing Agent", "supplier_rank": 1}
    )
    values = {
        "name": f"{marker}-SHIPMENT",
        "country_of_origin_id": env.ref("base.us").id,
        "transport_mode": "air",
        "airway_bill": f"{marker}-AWB",
        "proforma_invoice": f"{marker}-PROFORMA",
        "commercial_invoice": f"{marker}-COMMERCIAL",
        "import_permit_number": f"{marker}-PERMIT",
        "permit_issue_date": today - timedelta(days=30),
        "permit_expiry_date": today + timedelta(days=335),
        "letter_of_credit": f"{marker}-LC",
        "departure_date": today - timedelta(days=15),
        "expected_arrival_date": today - timedelta(days=10),
        "arrival_date": today - timedelta(days=9),
        "customs_entry_number": f"{marker}-CUSTOMS",
        "customs_clearance_date": today - timedelta(days=7),
        "freight_forwarder_id": forwarder.id,
        "clearing_agent_id": clearing.id,
        "landed_costs_confirmed": True,
        "cold_chain": True,
        "min_temperature": 2.0,
        "max_temperature": 8.0,
        "notes": f"Controlled acceptance scenario {marker}.",
    }
    if costs:
        values.update(
            {
                "freight_cost": 8.0,
                "insurance_cost": 2.0,
                "customs_duty": 10.0,
                "other_landed_cost": 5.0,
            }
        )
    shipment.write(values)
    shipment.line_ids.write(
        {
            "batch_number": lot_name,
            "manufacturing_date": today - timedelta(days=60),
            "expiry_date": today + timedelta(days=expiry_days),
            "coa_received": True,
            "registration_verified": True,
        }
    )
    env["medical.compliance.document"].create(
        {
            "name": f"{marker} Certificate of Analysis",
            "document_type": "coa",
            "reference": f"{marker}-COA",
            "partner_id": supplier.id,
            "product_id": shipment.line_ids.product_id.product_tmpl_id.id,
            "shipment_id": shipment.id,
            "issue_date": today - timedelta(days=60),
            "expiry_date": today + timedelta(days=expiry_days),
            "issuing_authority": "Controlled Workflow Quality Laboratory",
        }
    )
    shipment.action_in_transit()
    shipment.action_customs()
    shipment.action_quarantine()
    shipment.action_release()
    shipment.action_close_shipment()
    lot = env["stock.lot"].search([("name", "=", lot_name)], limit=1)
    return lot


def transfer_to_medical_operation(shipment):
    receipt = shipment.picking_id
    medical_picking = receipt.move_ids.move_dest_ids.picking_id[:1]
    medical_picking.action_assign()
    medical_picking.with_context(
        skip_immediate=True,
        skip_backorder=True,
        preserve_incoming_lot=True,
    ).button_validate()
    return medical_picking.medical_operation_id


def approve_finance(source):
    approval = source.globalheal_finance_approval_ids.filtered("is_current")[:1]
    assert approval.state == "pending", approval.state
    assert approval.requested_by_id != finance_approver
    approval.with_user(finance_approver).action_approve()
    assert approval.state == "approved", approval.state
    return approval


def finalize_settlement(move, label):
    open_line = move.line_ids.filtered(
        lambda line: line.account_id.account_type
        in ("asset_receivable", "liability_payable")
        and not line.reconciled
    )[:1]
    if not open_line:
        return env["account.move"]
    bank = env["account.journal"].search(
        [("company_id", "=", company.id), ("type", "=", "bank")], limit=1
    )
    amount = abs(open_line.amount_residual)
    is_receivable = open_line.account_id.account_type == "asset_receivable"
    entry = env["account.move"].create(
        {
            "move_type": "entry",
            "journal_id": bank.id,
            "date": today,
            "ref": label,
            "line_ids": [
                Command.create(
                    {
                        "name": label,
                        "account_id": bank.default_account_id.id,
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
    entry.action_post()
    counterpart = entry.line_ids.filtered(
        lambda line: line.account_id == open_line.account_id
    )
    (open_line + counterpart).reconcile()
    return entry


def payload(medical_import):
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
    rejected_import = env["medical.import"].search(
        [("name", "=", REJECT_MARKER)], limit=1
    )
    rejected_operation = env["medical.operation"].search(
        [("medical_import_id", "=", rejected_import.id)], limit=1
    )
    return {
        "marker": MARKER,
        "purchase_order_id": purchase.id,
        "purchase_order": purchase.name,
        "shipment_id": shipment.id,
        "shipment": shipment.name,
        "shipment_state": shipment.state,
        "bill_id": bill.id,
        "bill": bill.name,
        "bill_approval": bill.globalheal_finance_approval_state,
        "bill_payment_state": bill.payment_state,
        "landed_cost_id": shipment.globalheal_landed_cost_ids[:1].id,
        "landed_cost": shipment.globalheal_landed_cost_ids[:1].name,
        "landed_cost_approval": shipment.globalheal_landed_cost_ids[:1].globalheal_finance_approval_state,
        "sale_order_id": sale.id,
        "sale_order": sale.name,
        "commercial_approval": sale.commercial_approval_state,
        "commercial_triggers": ", ".join(
            sale.approval_ids.filtered("is_current").mapped("approval_type")
        ),
        "reserved_fefo_lot": delivery.move_line_ids.lot_id.name,
        "delivery": delivery.name,
        "delivery_state": delivery.state,
        "invoice_id": invoice.id,
        "invoice": invoice.name,
        "invoice_payment_state": invoice.payment_state,
        "rejected_import_id": rejected_import.id,
        "rejected_operation_id": rejected_operation.id,
        "rejected_operation": rejected_operation.name,
        "rejected_state": rejected_operation.state,
        "rejected_lot": rejected_operation.picking_id.move_line_ids.lot_id.name,
    }


existing = env["medical.import"].search([("name", "=", MARKER)], limit=1)
if existing:
    print("CONTROL_E2E_ALREADY_EXISTS", json.dumps(payload(existing), default=str))
else:
    original_settings = {
        field: company[field]
        for field in (
            "globalheal_vendor_bill_approval_threshold",
            "globalheal_payment_approval_threshold",
            "globalheal_landed_cost_approval_threshold",
            "globalheal_cfo_approval_threshold",
            "medical_minimum_sale_margin",
            "medical_high_value_sale_amount",
            "medical_enforce_pricelist_channel",
            "medical_enforce_max_retail_price",
        )
    }
    company.write(
        {
            "globalheal_vendor_bill_approval_threshold": 0.0,
            "globalheal_payment_approval_threshold": 0.0,
            "globalheal_landed_cost_approval_threshold": 0.0,
            "globalheal_cfo_approval_threshold": 1_000_000.0,
            "medical_minimum_sale_margin": 30.0,
            "medical_high_value_sale_amount": 1_000_000.0,
            "medical_enforce_pricelist_channel": False,
            "medical_enforce_max_retail_price": False,
        }
    )

    finance_approver = get_or_create_user(
        "control-e2e-finance",
        "CONTROL E2E Independent Finance Approver",
        [
            "base.group_user",
            "globalheal_finance_control.group_globalheal_finance_approver",
        ],
    )
    commercial_approver = get_or_create_user(
        "control-e2e-commercial",
        "CONTROL E2E Commercial Approver",
        [
            "base.group_user",
            "medical_sales_control.group_medical_sales_commercial_approver",
        ],
    )
    compliance_reviewer = get_or_create_user(
        "control-e2e-compliance",
        "CONTROL E2E Compliance Reviewer",
        [
            "base.group_user",
            "medical_import_routing.group_medical_compliance_reviewer",
        ],
    )

    supplier = env["res.partner"].create(
        {"name": f"{MARKER} International Supplier", "supplier_rank": 1}
    )
    customer = env["res.partner"].create(
        {
            "name": f"{MARKER} Active Pharmacy",
            "customer_rank": 1,
            "commercial_status": "active",
            "payment_credit_limit": 1_000_000.0,
        }
    )
    warehouse = env["stock.warehouse"].create(
        {"name": f"{MARKER} Controlled Warehouse", "code": "CTL1"}
    )
    warehouse.reception_steps = "three_steps"
    warehouse.wh_qc_stock_loc_id.write(
        {"name": f"{MARKER} Medical Operation", "is_medical_operation_location": True}
    )
    warehouse.qc_type_id.name = f"{MARKER} Input to Medical Operation"
    warehouse.store_type_id.name = f"{MARKER} Medical Operation to Stock"

    product = create_product(
        f"{MARKER} Amoxicillin 500mg Capsules", "CTL-AMOX-500"
    )
    medical_import, purchase, shipment = create_import_purchase(
        MARKER, supplier, product, warehouse, 10.0
    )

    # Mandatory vendor-bill maker/checker approval and supplier payment approval.
    purchase_line = purchase.order_line[:1]
    bill = env["account.move"].create(
        {
            "move_type": "in_invoice",
            "partner_id": supplier.id,
            "invoice_date": today,
            "ref": MARKER,
            "invoice_origin": purchase.name,
            "globalheal_finance_request_reason": "PO, supplier, quantity, and price matched",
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
    bill.action_submit_globalheal_finance_approval()
    approve_finance(bill)
    bill.action_post()
    supplier_wizard = env["account.payment.register"].with_context(
        active_model="account.move",
        active_ids=bill.ids,
        dont_redirect_to_payments=True,
    ).create({"globalheal_finance_request_reason": "Approved supplier settlement"})
    supplier_wizard.action_create_payments()
    supplier_payment = env["account.payment"].search(
        [("partner_id", "=", supplier.id), ("amount", "=", bill.amount_total)],
        order="id desc",
        limit=1,
    )
    assert supplier_payment.globalheal_finance_approval_state == "pending"
    approve_finance(supplier_payment)
    supplier_payment.action_post()
    finalize_settlement(bill, f"{MARKER} Approved Supplier Settlement")

    # Import receipt -> medical review -> approved released stock.
    early_lot = complete_shipment_data(
        shipment, MARKER, f"{MARKER}-LOT-EARLY", 300, costs=True
    )
    operation = transfer_to_medical_operation(shipment)
    operation.write(
        {"compliance_notes": "CoA, registration, expiry, batch, and cold chain verified."}
    )
    operation.with_user(compliance_reviewer).action_start_review()
    operation.with_user(compliance_reviewer).action_approve()

    # Landed-cost Finance approval and posting.
    landed_cost = shipment.globalheal_landed_cost_ids.filtered(
        lambda cost: cost.state in ("draft", "done")
    )[:1] or shipment._globalheal_create_landed_cost()
    assert landed_cost.state == "draft"
    landed_cost.action_submit_globalheal_finance_approval()
    approve_finance(landed_cost)
    landed_cost.button_validate()

    # Final landed cost becomes the price basis; commercial approver approves pricing.
    product.invalidate_recordset()
    product.with_context(skip_medical_price_expiry=True).write(
        {
            "list_price": 15.0,
            "medical_cost_source": landed_cost.name,
            "medical_cost_effective_date": today,
            "medical_pricing_state": "draft",
        }
    )
    product.action_submit_medical_pricing()
    product.with_user(commercial_approver).sudo().action_approve_medical_pricing()

    # A later-expiring released lot proves FEFO selects the imported earlier lot.
    late_lot = env["stock.lot"].create(
        {
            "name": f"{MARKER}-LOT-LATE",
            "product_id": product.id,
            "company_id": company.id,
            "expiration_date": fields.Datetime.add(fields.Datetime.now(), days=600),
            "compliance_status": "approved",
            "quality_status": "released",
        }
    )
    env["stock.quant"]._update_available_quantity(
        product, warehouse.lot_stock_id, 3.0, lot_id=late_lot
    )

    # Low-margin / below-floor commercial exception with independent approval.
    sale = env["sale.order"].create(
        {
            "partner_id": customer.id,
            "warehouse_id": warehouse.id,
            "client_order_ref": MARKER,
            "approval_request_reason": "Strategic pharmacy launch price",
            "order_line": [
                Command.create(
                    {
                        "product_id": product.id,
                        "product_uom_qty": 2.0,
                        "price_unit": 15.0,
                    }
                )
            ],
        }
    )
    product.invalidate_recordset(["medical_pricing_state"])
    if product.medical_pricing_state != "approved":
        product.medical_pricing_state = "draft"
        product.action_submit_medical_pricing()
        product.with_user(commercial_approver).sudo().action_approve_medical_pricing()
    assert sale._required_approval_types()
    sale.action_submit_commercial_approval()
    commercial_requests = sale.approval_ids.filtered(
        lambda approval: approval.is_current and approval.state == "pending"
    )
    assert commercial_requests
    commercial_requests.with_user(commercial_approver).action_approve()
    assert sale.commercial_approval_state == "approved"
    sale.action_confirm()
    delivery = sale.picking_ids.filtered(
        lambda picking: picking.picking_type_code == "outgoing"
    )[:1]
    delivery.action_assign()
    assert delivery.move_line_ids.lot_id == early_lot, delivery.move_line_ids.lot_id.name
    assert early_lot.expiration_date < late_lot.expiration_date
    delivery.move_line_ids.write({"quantity": 2.0, "picked": True})
    delivery.move_ids.picked = True
    delivery.with_context(skip_immediate=True, skip_backorder=True).button_validate()

    invoice = sale._create_invoices()
    invoice.write({"invoice_date": today, "ref": MARKER})
    invoice.action_post()
    customer_wizard = env["account.payment.register"].with_context(
        active_model="account.move",
        active_ids=invoice.ids,
        dont_redirect_to_payments=True,
    ).create({})
    customer_wizard.action_create_payments()
    finalize_settlement(invoice, f"{MARKER} Customer Receipt")

    # Separate reject branch: received lot reaches review but never saleable stock.
    rejected_product = create_product(
        f"{REJECT_MARKER} Quarantined Injection", "CTL-REJECT-INJ"
    )
    rejected_import, rejected_purchase, rejected_shipment = create_import_purchase(
        REJECT_MARKER, supplier, rejected_product, warehouse, 3.0
    )
    rejected_lot = complete_shipment_data(
        rejected_shipment,
        REJECT_MARKER,
        f"{REJECT_MARKER}-LOT-001",
        400,
        costs=False,
    )
    rejected_operation = transfer_to_medical_operation(rejected_shipment)
    rejected_operation.write(
        {"compliance_notes": "Rejected: simulated CoA assay result outside specification."}
    )
    rejected_operation.with_user(compliance_reviewer).action_start_review()
    rejected_operation.with_user(compliance_reviewer).action_reject()

    # End-to-end acceptance checks, including balanced posted entries and dashboard.
    assert bill.globalheal_finance_approval_state == "approved"
    assert supplier_payment.globalheal_finance_approval_state == "approved"
    assert bill.line_ids.filtered(
        lambda line: line.account_id.account_type == "liability_payable"
    ).reconciled
    assert landed_cost.state == "done"
    assert landed_cost.globalheal_finance_approval_state == "approved"
    assert operation.state == "approved"
    assert early_lot.quality_status == "released"
    assert delivery.state == "done"
    assert sale.order_line.qty_delivered == 2.0
    assert invoice.payment_state == "paid", invoice.payment_state
    assert invoice.line_ids.filtered(
        lambda line: line.account_id.account_type == "asset_receivable"
    ).reconciled
    assert rejected_operation.state == "rejected"
    assert rejected_lot.quality_status == "rejected"
    rejected_stock_qty = sum(
        env["stock.quant"].search(
            [
                ("product_id", "=", rejected_product.id),
                ("lot_id", "=", rejected_lot.id),
                ("location_id", "child_of", warehouse.lot_stock_id.id),
            ]
        ).mapped("quantity")
    )
    assert rejected_stock_qty == 0.0, rejected_stock_qty
    for move in bill | invoice | landed_cost.account_move_id:
        assert move.state == "posted", move.state
        assert abs(sum(move.line_ids.mapped("balance"))) < 0.01, move.name
    dashboard = env["account.move"].with_user(finance_approver).sudo().get_globalheal_finance_dashboard()
    assert all(key in dashboard for key in ("receivables", "payables", "imports", "inventory"))

    company.write(original_settings)
    env.cr.commit()
    print("CONTROL_E2E_CREATED", json.dumps(payload(medical_import), default=str))
