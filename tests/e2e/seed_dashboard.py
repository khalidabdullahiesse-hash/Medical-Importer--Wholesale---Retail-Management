"""Seed deterministic Medical Accounting Dashboard data in a disposable DB.

Run through ``odoo shell``. The script intentionally uses posted account moves,
reconciliation, real stock receipts, lots, quants, and landed-cost records.
"""

from datetime import timedelta

from odoo import Command, fields


company = env.company
today = fields.Date.context_today(env.user)
marker = env["res.partner"].search([("name", "=", "MED-TEST Customer Pharmacy")])
if marker:
    print("MED_TEST_ALREADY_SEEDED")
else:
    company.write(
        {
            "globalheal_vendor_bill_approval_threshold": 1_000_000_000.0,
            "globalheal_payment_approval_threshold": 1_000_000_000.0,
            "globalheal_credit_note_approval_threshold": 1_000_000_000.0,
            "globalheal_landed_cost_approval_threshold": 1_000_000_000.0,
        }
    )
    admin = env.ref("base.user_admin")
    admin.write(
        {
            "login": "admin",
            "password": "admin",
            "group_ids": [
                Command.link(
                    env.ref(
                        "globalheal_finance_control.group_globalheal_finance_cfo"
                    ).id
                )
            ],
        }
    )
    sales_user = env["res.users"].create(
        {
            "name": "MED-TEST Sales User",
            "login": "med-test-sales",
            "password": "sales-test",
            "email": "med-test-sales@example.test",
            "company_id": company.id,
            "company_ids": [Command.set([company.id])],
            "group_ids": [
                Command.set(
                    [
                        env.ref("base.group_user").id,
                        env.ref("sales_team.group_sale_salesman").id,
                    ]
                )
            ],
        }
    )

    Account = env["account.account"]

    def account(account_type, code_prefix=None):
        domain = [
            ("company_ids", "in", company.id),
            ("account_type", "=", account_type),
        ]
        if code_prefix:
            domain.append(("code", "=like", f"{code_prefix}%"))
        return Account.search(domain, limit=1)

    receivable = account("asset_receivable")
    payable = account("liability_payable")
    income = account("income")
    expense = account("expense")
    cash_account = account("asset_cash")
    equity = account("equity") or account("equity_unaffected")
    current_asset = account("asset_current")
    cogs = account("expense_direct_cost")
    if not cogs:
        cogs = Account.create(
            {
                "name": "MED-TEST Cost of Medicines Sold",
                "code": "MEDCOGS",
                "account_type": "expense_direct_cost",
                "company_ids": [Command.set([company.id])],
            }
        )

    Journal = env["account.journal"]
    sales_journal = Journal.search(
        [("company_id", "=", company.id), ("type", "=", "sale")], limit=1
    )
    purchase_journal = Journal.search(
        [("company_id", "=", company.id), ("type", "=", "purchase")], limit=1
    )
    general_journal = Journal.search(
        [("company_id", "=", company.id), ("type", "=", "general")], limit=1
    )
    cash_journal = Journal.search(
        [("company_id", "=", company.id), ("type", "=", "cash")], limit=1
    )
    if not cash_journal:
        cash_journal = Journal.create(
            {
                "name": "MED-TEST Cash",
                "code": "MTC",
                "type": "cash",
                "company_id": company.id,
                "default_account_id": cash_account.id,
            }
        )
    bank_journal = Journal.search(
        [("company_id", "=", company.id), ("type", "=", "bank")], limit=1
    )

    Partner = env["res.partner"]

    def partner(name, customer=False, supplier=False):
        return Partner.create(
            {
                "name": name,
                "customer_rank": 1 if customer else 0,
                "supplier_rank": 1 if supplier else 0,
                "property_account_receivable_id": receivable.id,
                "property_account_payable_id": payable.id,
            }
        )

    pharmacy = partner("MED-TEST Customer Pharmacy", customer=True)
    hospital = partner("MED-TEST Hospital", customer=True)
    retail = partner("MED-TEST Retail Customer", customer=True)
    foreign_supplier = partner("MED-TEST Foreign Supplier", supplier=True)
    local_supplier = partner("MED-TEST Local Supplier", supplier=True)

    ProductCategory = env["product.category"]
    medical_category = ProductCategory.create(
        {
            "name": "MED-TEST Medicines",
            "is_medical_category": True,
            "property_cost_method": "fifo",
        }
    )
    equipment_category = ProductCategory.create(
        {
            "name": "MED-TEST Medical Equipment",
            "property_cost_method": "fifo",
        }
    )
    Product = env["product.product"]

    def product(name, category, cost, price, tracked=True):
        return Product.with_context(
            medical_expiry_allow_missing_shelf_life=True
        ).create(
            {
                "name": name,
                "categ_id": category.id,
                "is_storable": True,
                "sale_ok": True,
                "purchase_ok": True,
                "tracking": "lot" if tracked else "none",
                "use_expiration_date": tracked,
                "expiration_time": 365 if tracked else 0,
                "standard_price": cost,
                "list_price": price,
                "property_account_income_id": income.id,
                "property_account_expense_id": expense.id,
            }
        )

    antibiotic = product(
        "MED-TEST Antibiotic", medical_category, 100.0, 180.0, tracked=True
    )
    painkiller = product(
        "MED-TEST Painkiller", medical_category, 50.0, 85.0, tracked=True
    )
    equipment = product(
        "MED-TEST Medical Equipment",
        equipment_category,
        200.0,
        260.0,
        tracked=False,
    )

    warehouse = env["stock.warehouse"].search(
        [("company_id", "=", company.id)], limit=1
    )
    supplier_location = env.ref("stock.stock_location_suppliers")
    stock_location = warehouse.lot_stock_id
    Lot = env["stock.lot"]

    lot_specs = [
        (antibiotic, "MED-TEST-AB-EXPIRED", 10.0, today - timedelta(days=10), "released"),
        (antibiotic, "MED-TEST-AB-NEAR", 20.0, today + timedelta(days=20), "quarantine"),
        (antibiotic, "MED-TEST-AB-VALID", 30.0, today + timedelta(days=240), "released"),
        (painkiller, "MED-TEST-PK-60", 40.0, today + timedelta(days=55), "released"),
        (painkiller, "MED-TEST-PK-REJECT", 10.0, today + timedelta(days=200), "rejected"),
    ]
    receipt = env["stock.picking"].create(
        {
            "picking_type_id": warehouse.in_type_id.id,
            "location_id": supplier_location.id,
            "location_dest_id": stock_location.id,
            "origin": "MED-TEST Import Receipt",
        }
    )
    for stocked_product in (antibiotic, painkiller, equipment):
        quantity = (
            sum(spec[2] for spec in lot_specs if spec[0] == stocked_product)
            if stocked_product.tracking != "none"
            else 5.0
        )
        move = env["stock.move"].create(
            {
                "picking_id": receipt.id,
                "product_id": stocked_product.id,
                "product_uom_qty": quantity,
                "product_uom": stocked_product.uom_id.id,
                "location_id": supplier_location.id,
                "location_dest_id": stock_location.id,
            }
        )
    receipt.action_confirm()
    receipt.move_ids.move_line_ids.unlink()
    for stocked_product, lot_name, quantity, expiry, quality in lot_specs:
        lot = Lot.create(
            {
                "name": lot_name,
                "product_id": stocked_product.id,
                "company_id": company.id,
                "expiration_date": expiry,
                "quality_status": quality,
            }
        )
        move = receipt.move_ids.filtered(
            lambda item, product=stocked_product: item.product_id == product
        )
        env["stock.move.line"].create(
            {
                "move_id": move.id,
                "picking_id": receipt.id,
                "product_id": stocked_product.id,
                "product_uom_id": stocked_product.uom_id.id,
                "location_id": supplier_location.id,
                "location_dest_id": stock_location.id,
                "lot_id": lot.id,
                "quantity": quantity,
                "picked": True,
            }
        )
        move.picked = True
    equipment_move = receipt.move_ids.filtered(
        lambda item: item.product_id == equipment
    )
    env["stock.move.line"].create(
        {
            "move_id": equipment_move.id,
            "picking_id": receipt.id,
            "product_id": equipment.id,
            "product_uom_id": equipment.uom_id.id,
            "location_id": supplier_location.id,
            "location_dest_id": stock_location.id,
            "quantity": 5.0,
            "picked": True,
        }
    )
    equipment_move.picked = True
    receipt.with_context(
        skip_expired=True,
        preserve_incoming_lot=True,
        medical_expiry_skip_quarantine=True,
        skip_immediate=True,
        skip_backorder=True,
    ).button_validate()

    def post_invoice(partner_record, amount, due_date, label):
        invoice = env["account.move"].create(
            {
                "move_type": "out_invoice",
                "journal_id": sales_journal.id,
                "partner_id": partner_record.id,
                "invoice_date": today,
                "invoice_date_due": due_date,
                "ref": label,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": label,
                            "quantity": 1.0,
                            "price_unit": amount,
                            "account_id": income.id,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        return invoice

    def post_bill(partner_record, amount, due_date, label):
        bill = env["account.move"].create(
            {
                "move_type": "in_invoice",
                "journal_id": purchase_journal.id,
                "partner_id": partner_record.id,
                "invoice_date": today,
                "invoice_date_due": due_date,
                "ref": label,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": label,
                            "quantity": 1.0,
                            "price_unit": amount,
                            "account_id": expense.id,
                        }
                    )
                ],
            }
        )
        bill.action_post()
        return bill

    def post_entry(label, line_values, date=today, journal=general_journal):
        move = env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": journal.id,
                "date": date,
                "ref": label,
                "line_ids": [Command.create(values) for values in line_values],
            }
        )
        move.action_post()
        return move

    # Opening liquidity: cash 5,000 and bank 10,000.
    post_entry(
        "MED-TEST Opening Cash",
        [
            {"name": "Opening cash", "account_id": cash_journal.default_account_id.id, "debit": 5000.0},
            {"name": "Opening equity", "account_id": equity.id, "credit": 5000.0},
        ],
        journal=cash_journal,
    )
    post_entry(
        "MED-TEST Opening Bank",
        [
            {"name": "Opening bank", "account_id": bank_journal.default_account_id.id, "debit": 10000.0},
            {"name": "Opening equity", "account_id": equity.id, "credit": 10000.0},
        ],
        journal=bank_journal,
    )

    overdue_invoice = post_invoice(
        pharmacy, 1000.0, today - timedelta(days=14), "MED-TEST Overdue Wholesale"
    )
    future_invoice = post_invoice(
        hospital, 2000.0, today + timedelta(days=17), "MED-TEST Hospital Credit"
    )
    paid_invoice = post_invoice(
        retail, 500.0, today, "MED-TEST Cash Retail Sale"
    )

    partial_receipt = post_entry(
        "MED-TEST Partial Customer Receipt",
        [
            {"name": "Cash receipt", "account_id": cash_journal.default_account_id.id, "debit": 400.0},
            {"name": "Pharmacy partial", "account_id": receivable.id, "partner_id": pharmacy.id, "credit": 400.0},
        ],
        journal=cash_journal,
    )
    (
        overdue_invoice.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        + partial_receipt.line_ids.filtered(
            lambda line: line.account_id == receivable
        )
    ).reconcile()
    paid_receipt = post_entry(
        "MED-TEST Full Customer Receipt",
        [
            {"name": "Bank receipt", "account_id": bank_journal.default_account_id.id, "debit": 500.0},
            {"name": "Retail paid", "account_id": receivable.id, "partner_id": retail.id, "credit": 500.0},
        ],
        journal=bank_journal,
    )
    (
        paid_invoice.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        + paid_receipt.line_ids.filtered(lambda line: line.account_id == receivable)
    ).reconcile()

    # A paid refund reduces posted revenue without leaving a receivable.
    post_entry(
        "MED-TEST Customer Refund",
        [
            {"name": "Sales refund", "account_id": income.id, "debit": 200.0},
            {"name": "Refund paid", "account_id": cash_journal.default_account_id.id, "credit": 200.0},
        ],
        journal=cash_journal,
    )
    # Period COGS 1,800 and operating expenses 700.
    post_entry(
        "MED-TEST Cost of Goods Sold",
        [
            {"name": "Medicine cost", "account_id": cogs.id, "debit": 1800.0},
            {"name": "Inventory issued", "account_id": current_asset.id, "credit": 1800.0},
        ],
    )
    for label, amount in (
        ("Warehouse Rent", 250.0),
        ("Transportation", 100.0),
        ("Customs Clearance", 120.0),
        ("Salaries", 100.0),
        ("Electricity", 80.0),
        ("Bank Fees", 50.0),
    ):
        post_entry(
            f"MED-TEST {label}",
            [
                {"name": label, "account_id": expense.id, "debit": amount},
                {"name": label, "account_id": bank_journal.default_account_id.id, "credit": amount},
            ],
            journal=bank_journal,
        )

    overdue_bill = post_bill(
        foreign_supplier,
        1500.0,
        today - timedelta(days=20),
        "MED-TEST Overdue Foreign Bill",
    )
    due_bill = post_bill(
        local_supplier,
        900.0,
        today + timedelta(days=5),
        "MED-TEST Bill Due This Week",
    )
    paid_bill = post_bill(
        local_supplier, 600.0, today, "MED-TEST Paid Supplier Bill"
    )
    supplier_payment = post_entry(
        "MED-TEST Supplier Payment",
        [
            {"name": "Supplier paid", "account_id": payable.id, "partner_id": local_supplier.id, "debit": 600.0},
            {"name": "Bank payment", "account_id": bank_journal.default_account_id.id, "credit": 600.0},
        ],
        journal=bank_journal,
    )
    (
        paid_bill.line_ids.filtered(
            lambda line: line.account_id.account_type == "liability_payable"
        )
        + supplier_payment.line_ids.filtered(lambda line: line.account_id == payable)
    ).reconcile()

    shipment = env["medical.import.shipment"].create(
        {
            "name": "MED-TEST Import Shipment",
            "supplier_id": foreign_supplier.id,
            "state": "customs",
            "currency_id": company.currency_id.id,
            "goods_value": 10000.0,
            "freight_cost": 800.0,
            "insurance_cost": 150.0,
            "customs_duty": 1000.0,
            "other_landed_cost": 600.0,
            "picking_id": receipt.id,
        }
    )
    landed_service = Product.create(
        {
            "name": "MED-TEST Import Charges",
            "type": "service",
            "is_storable": False,
            "landed_cost_ok": True,
            "split_method_landed_cost": "by_current_cost_price",
            "property_account_expense_id": expense.id,
        }
    )
    landed_cost = env["stock.landed.cost"].create(
        {
            "date": today,
            "account_journal_id": general_journal.id,
            "picking_ids": [Command.set([receipt.id])],
            "globalheal_import_shipment_id": shipment.id,
            "cost_lines": [
                Command.create(
                    {
                        "name": "MED-TEST Freight, duty and clearing",
                        "product_id": landed_service.id,
                        "price_unit": 2550.0,
                        "split_method": "by_current_cost_price",
                        "account_id": expense.id,
                    }
                )
            ],
        }
    )
    landed_cost.compute_landed_cost()

    dashboard = env["account.move"].get_globalheal_finance_dashboard()
    print(
        "MED_TEST_SEEDED",
        {
            "sales": dashboard["kpis"]["sales"],
            "gross_profit": dashboard["kpis"]["gross_profit"],
            "net_profit": dashboard["kpis"]["net_profit"],
            "receivables": dashboard["kpis"]["receivables"],
            "payables": dashboard["kpis"]["payables"],
            "inventory_value": dashboard["kpis"]["inventory_value"],
            "expired_value": dashboard["inventory"]["expired_value"],
            "near_expiry_value": dashboard["inventory"]["near_expiry_value"],
            "estimated_import": dashboard["imports"]["estimated_cost"],
            "actual_import": dashboard["imports"]["actual_landed_cost"],
        },
    )

env.cr.commit()
