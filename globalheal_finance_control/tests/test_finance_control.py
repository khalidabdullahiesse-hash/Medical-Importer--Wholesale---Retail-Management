from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestGlobalHealFinanceControl(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write(
            {
                "globalheal_vendor_bill_approval_threshold": 0.0,
                "globalheal_payment_approval_threshold": 0.0,
                "globalheal_credit_note_approval_threshold": 0.0,
                "globalheal_landed_cost_approval_threshold": 0.0,
                "globalheal_cfo_approval_threshold": 1_000_000.0,
            }
        )
        cls.vendor = cls.env["res.partner"].create(
            {"name": "Finance Test Vendor", "supplier_rank": 1}
        )
        cls.customer = cls.env["res.partner"].create(
            {"name": "Finance Test Customer", "customer_rank": 1}
        )
        cls.expense_account = cls.env["account.account"].search(
            [
                ("company_ids", "in", cls.company.id),
                ("account_type", "=", "expense"),
            ],
            limit=1,
        )
        cls.income_account = cls.env["account.account"].search(
            [
                ("company_ids", "in", cls.company.id),
                ("account_type", "=", "income"),
            ],
            limit=1,
        )
        assert cls.expense_account, "The configured chart must provide an expense account"
        assert cls.income_account, "The configured chart must provide an income account"
        cls.approver = new_test_user(
            cls.env,
            login="finance-approver-test",
            groups="globalheal_finance_control.group_globalheal_finance_approver",
            company_id=cls.company.id,
        )
        cls.cfo = new_test_user(
            cls.env,
            login="finance-cfo-test",
            groups="globalheal_finance_control.group_globalheal_finance_cfo",
            company_id=cls.company.id,
        )

    def _vendor_bill(self, amount=100.0):
        return self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.vendor.id,
                "invoice_date": "2026-07-01",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Imported medical supplies",
                            "quantity": 1.0,
                            "price_unit": amount,
                            "account_id": self.expense_account.id,
                        }
                    )
                ],
            }
        )

    def test_configured_accounting_baseline_is_available(self):
        self.assertTrue(self.company.currency_id)
        self.assertTrue(self.company.account_fiscal_country_id)
        self.assertTrue(self.company.chart_template)

    def test_finance_dashboard_is_the_accounting_landing_page(self):
        menu = self.env.ref("account.menu_board_journal_1")
        dashboard_action = self.env.ref(
            "globalheal_finance_control.action_globalheal_finance_dashboard"
        )
        self.assertEqual(menu.action, dashboard_action)
        self.assertEqual(dashboard_action.path, "accounting")
        self.assertEqual(
            self.env.ref("account.open_account_journal_dashboard_kanban").path,
            "accounting-journal-dashboard",
        )
        self.assertIn(
            self.env.ref(
                "globalheal_finance_control.group_globalheal_finance_user"
            ),
            menu.group_ids,
        )

    def test_vendor_bill_requires_independent_approval_before_posting(self):
        bill = self._vendor_bill()
        with self.assertRaisesRegex(ValidationError, "Finance approval is required"):
            bill.action_post()

        bill.write({"globalheal_finance_request_reason": "Matched to approved purchase"})
        bill.action_submit_globalheal_finance_approval()
        approval = bill.globalheal_finance_approval_ids.filtered("is_current")
        self.assertEqual(bill.globalheal_finance_approval_state, "pending")
        self.assertEqual(approval.approval_type, "vendor_bill")

        self.env.user.group_ids |= self.env.ref(
            "globalheal_finance_control.group_globalheal_finance_approver"
        )
        with self.assertRaisesRegex(AccessError, "cannot approve your own"):
            approval.action_approve()

        approval.with_user(self.approver).action_approve()
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(bill.globalheal_finance_approval_state, "approved")

    def test_approved_bill_is_expired_when_financial_content_changes(self):
        bill = self._vendor_bill()
        bill.globalheal_finance_request_reason = "Initial invoice check"
        bill.action_submit_globalheal_finance_approval()
        approval = bill.globalheal_finance_approval_ids.filtered("is_current")
        approval.with_user(self.approver).action_approve()

        bill.write(
            {
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Additional charge",
                            "quantity": 1.0,
                            "price_unit": 10.0,
                            "account_id": self.expense_account.id,
                        }
                    )
                ]
            }
        )
        self.assertEqual(bill.globalheal_finance_approval_state, "expired")
        self.assertFalse(approval.is_current)

    def test_cfo_threshold_enforces_cfo_group(self):
        self.company.globalheal_cfo_approval_threshold = 50.0
        bill = self._vendor_bill(100.0)
        bill.globalheal_finance_request_reason = "High-value import"
        bill.action_submit_globalheal_finance_approval()
        approval = bill.globalheal_finance_approval_ids.filtered("is_current")
        self.assertTrue(approval.requires_cfo)
        with self.assertRaisesRegex(AccessError, "requires a GlobalHeal CFO"):
            approval.with_user(self.approver).action_approve()
        approval.with_user(self.cfo).action_approve()
        self.assertEqual(approval.state, "approved")

    def test_customer_service_credit_note_uses_finance_approval(self):
        credit = self.env["account.move"].create(
            {
                "move_type": "out_refund",
                "partner_id": self.customer.id,
                "invoice_date": "2026-07-01",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Service credit",
                            "quantity": 1.0,
                            "price_unit": 25.0,
                            "account_id": self.income_account.id,
                        }
                    )
                ],
            }
        )
        with self.assertRaisesRegex(ValidationError, "Finance approval is required"):
            credit.action_post()
        credit.globalheal_finance_request_reason = "Approved service adjustment"
        credit.action_submit_globalheal_finance_approval()
        credit.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.approver
        ).action_approve()
        credit.action_post()
        self.assertEqual(credit.state, "posted")

    def test_outgoing_payment_requires_approval_before_posting(self):
        journal = self.env["account.journal"].search(
            [("company_id", "=", self.company.id), ("type", "in", ("bank", "cash"))],
            limit=1,
        )
        method_line = journal.outbound_payment_method_line_ids[:1]
        self.assertTrue(method_line, "An outbound payment method must be configured")
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": self.vendor.id,
                "amount": 75.0,
                "currency_id": self.company.currency_id.id,
                "journal_id": journal.id,
                "payment_method_line_id": method_line.id,
                "globalheal_finance_request_reason": "Approved supplier settlement",
            }
        )
        with self.assertRaisesRegex(ValidationError, "Finance approval is required"):
            payment.action_post()
        payment.action_submit_globalheal_finance_approval()
        payment.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.approver
        ).action_approve()
        payment.action_post()
        self.assertNotEqual(payment.state, "draft")

    def test_vendor_payment_register_waits_for_approval_and_reconciles(self):
        bill = self._vendor_bill(75.0)
        bill.globalheal_finance_request_reason = "Matched vendor invoice"
        bill.action_submit_globalheal_finance_approval()
        bill.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.approver
        ).action_approve()
        bill.action_post()

        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move",
            active_ids=bill.ids,
            dont_redirect_to_payments=True,
        ).create(
            {
                "globalheal_finance_request_reason": "Approved supplier settlement",
            }
        )
        wizard.action_create_payments()
        payment = self.env["account.payment"].search(
            [("partner_id", "=", self.vendor.id)], order="id desc", limit=1
        )

        self.assertEqual(payment.state, "draft")
        self.assertEqual(payment.globalheal_finance_approval_state, "pending")
        payment.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.approver
        ).action_approve()
        payment.action_post()
        self.assertTrue(
            bill.line_ids.filtered(
                lambda line: line.account_type == "liability_payable"
            ).reconciled
        )

    def test_landed_cost_requires_finance_approval(self):
        cost = self.env["stock.landed.cost"].create(
            {
                "account_journal_id": self.env["account.journal"].search(
                    [
                        ("company_id", "=", self.company.id),
                        ("type", "=", "general"),
                    ],
                    limit=1,
                ).id,
                "cost_lines": [
                    Command.create(
                        {
                            "product_id": self.env.ref(
                                "globalheal_finance_control.product_landed_cost_freight"
                            ).product_variant_id.id,
                            "name": "Freight",
                            "price_unit": 50.0,
                            "split_method": "by_current_cost_price",
                        }
                    )
                ],
                "globalheal_finance_request_reason": "Matched freight invoice",
            }
        )
        with self.assertRaisesRegex(ValidationError, "Finance approval is required"):
            cost.button_validate()
        cost.action_submit_globalheal_finance_approval()
        approval = cost.globalheal_finance_approval_ids.filtered("is_current")
        self.assertEqual(approval.approval_type, "landed_cost")
        approval.with_user(self.approver).action_approve()
        self.assertEqual(cost.globalheal_finance_approval_state, "approved")

    def test_import_shipment_calculates_product_landed_unit_cost(self):
        category = self.env["product.category"].create(
            {"name": "Average Cost Imported Medicines"}
        )
        category.property_cost_method = "average"
        product = self.env["product.product"].create(
            {
                "name": "Landed Cost Medicine",
                "categ_id": category.id,
                "tracking": "none",
                "use_expiration_date": False,
                "standard_price": 10.0,
            }
        )
        product.is_storable = True
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.company.id)], limit=1
        )
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": warehouse.in_type_id.id,
                "location_id": warehouse.in_type_id.default_location_src_id.id,
                "location_dest_id": warehouse.lot_stock_id.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "product_id": product.id,
                "product_uom_qty": 10.0,
                "product_uom": product.uom_id.id,
                "picking_id": picking.id,
                "location_id": picking.location_id.id,
                "location_dest_id": picking.location_dest_id.id,
                "price_unit": 10.0,
            }
        )
        picking.action_confirm()
        move.quantity = 10.0
        move.picked = True
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()

        shipment = self.env["medical.import.shipment"].create(
            {
                "supplier_id": self.vendor.id,
                "picking_id": picking.id,
                "state": "closed",
                "currency_id": self.company.currency_id.id,
                "freight_cost": 20.0,
                "line_ids": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "quantity": 10.0,
                            "uom_id": product.uom_id.id,
                            "unit_price": 10.0,
                        }
                    )
                ],
            }
        )
        landed_cost = shipment._globalheal_create_landed_cost()
        line = shipment.line_ids

        self.assertAlmostEqual(line.globalheal_goods_cost, 100.0)
        self.assertAlmostEqual(line.globalheal_allocated_freight, 20.0)
        self.assertAlmostEqual(line.globalheal_total_product_cost, 120.0)
        self.assertAlmostEqual(line.globalheal_unit_landed_cost, 12.0)

        landed_cost.action_submit_globalheal_finance_approval()
        landed_cost.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.approver
        ).action_approve()
        landed_cost.button_validate()
        self.assertEqual(landed_cost.state, "done")
        self.assertEqual(product.medical_cost_source, landed_cost.display_name)

    def test_dashboard_contract_and_pending_count(self):
        bill = self._vendor_bill()
        bill.globalheal_finance_request_reason = "Dashboard pending item"
        bill.action_submit_globalheal_finance_approval()
        dashboard = self.env["account.move"].with_user(
            self.approver
        ).get_globalheal_finance_dashboard()
        self.assertEqual(dashboard["currency_id"], self.company.currency_id.id)
        self.assertGreaterEqual(dashboard["attention"]["pending_finance_approvals"], 1)
        self.assertIn("receivables", dashboard)
        self.assertIn("payables", dashboard)
        self.assertIn("month", dashboard)
        self.assertIn("kpis", dashboard)
        self.assertIn("profitability", dashboard)
        self.assertIn("inventory", dashboard)
        self.assertIn("imports", dashboard)
        self.assertIn("cash_flow", dashboard)
        self.assertIn("alerts", dashboard)
        self.assertEqual(len(dashboard["receivables"]["ageing"]), 5)
        self.assertEqual(len(dashboard["payables"]["ageing"]), 5)

    def test_dashboard_custom_period_is_normalized(self):
        dashboard = (
            self.env["account.move"]
            .with_user(self.approver)
            .get_globalheal_finance_dashboard(
                {
                    "period": "custom",
                    "date_from": "2026-07-20",
                    "date_to": "2026-07-01",
                }
            )
        )
        self.assertEqual(dashboard["period"]["date_from"], "2026-07-01")
        self.assertEqual(dashboard["period"]["date_to"], "2026-07-20")

    def test_dashboard_rejects_users_outside_finance_group(self):
        sales_user = new_test_user(
            self.env,
            login="dashboard-sales-test",
            groups="base.group_user",
            company_id=self.company.id,
        )
        with self.assertRaisesRegex(
            AccessError, "not allowed to view the finance dashboard"
        ):
            self.env["account.move"].with_user(
                sales_user
            ).get_globalheal_finance_dashboard()
