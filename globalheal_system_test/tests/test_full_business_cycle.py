from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from odoo.addons.medical_import_management.tests.common import MedicalTestCommon


@tagged("post_install", "-at_install", "globalheal_full_system")
class TestGlobalHealFullBusinessCycle(MedicalTestCommon):
    """One traceable transaction from medical import through customer settlement."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write(
            {
                "globalheal_vendor_bill_approval_threshold": 0.0,
                "globalheal_payment_approval_threshold": 0.0,
                "globalheal_landed_cost_approval_threshold": 0.0,
                "globalheal_cfo_approval_threshold": 1_000_000.0,
                "medical_enforce_pricelist_channel": False,
            }
        )
        cls.finance_approver = new_test_user(
            cls.env,
            login="full-cycle-finance-approver",
            groups="globalheal_finance_control.group_globalheal_finance_approver",
            company_id=cls.company.id,
        )
        cls.env.user.group_ids |= cls.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        cls.customer = cls.env["res.partner"].create(
            {
                "name": "Full Cycle Medical Customer",
                "customer_rank": 1,
                "commercial_status": "active",
                "payment_credit_limit": 1_000_000.0,
            }
        )
        cls.product.with_context(skip_medical_price_expiry=True).write(
            {
                "standard_price": 10.0,
                "list_price": 20.0,
                "medical_cost_source": "FULL-CYCLE-IMPORT",
                "medical_cost_effective_date": fields.Date.today(),
            }
        )
        cls.product.medical_pricing_state = "draft"
        cls.product.action_submit_medical_pricing()
        cls.product.action_approve_medical_pricing()

    def _create_vendor_bill(self, order):
        line = order.order_line[:1]
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": order.partner_id.id,
                "invoice_date": fields.Date.today(),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": line.product_id.id,
                            "purchase_line_id": line.id,
                            "name": line.name,
                            "quantity": line.product_qty,
                            "price_unit": line.price_unit,
                        }
                    )
                ],
                "globalheal_finance_request_reason": "PO, quantity, and supplier matched",
            }
        )
        bill.action_submit_globalheal_finance_approval()
        bill.globalheal_finance_approval_ids.filtered("is_current").with_user(
            self.finance_approver
        ).action_approve()
        bill.action_post()
        return bill

    def _register_payment(self, move, reason=None):
        amount = move.amount_residual
        values = {}
        if reason:
            values["globalheal_finance_request_reason"] = reason
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move",
            active_ids=move.ids,
            dont_redirect_to_payments=True,
        ).create(values)
        wizard.action_create_payments()
        payment = self.env["account.payment"].search(
            [
                ("partner_id", "=", move.commercial_partner_id.id),
                ("amount", "=", amount),
            ],
            order="id desc",
            limit=1,
        )
        self.assertTrue(payment, "The payment register must create a payment")
        if payment.globalheal_finance_approval_state == "pending":
            payment.globalheal_finance_approval_ids.filtered("is_current").with_user(
                self.finance_approver
            ).action_approve()
            payment.action_post()
        return payment

    def _assert_balanced(self, moves):
        for move in moves:
            self.assertEqual(move.state, "posted")
            self.assertAlmostEqual(sum(move.line_ids.mapped("balance")), 0.0, places=2)

    def test_medical_import_purchase_inventory_sales_and_accounting(self):
        # Medical operation -> purchase
        medical_import = self.env["medical.import"].create(
            {"name": "FULL-CYCLE-IMPORT-001", "supplier_id": self.supplier.id}
        )
        order = self._create_purchase_order(medical_import=medical_import)
        self.assertEqual(medical_import.state, "ordered")
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.medical_import_id, medical_import)

        # Purchase -> accounts payable -> approved supplier settlement
        bill = self._create_vendor_bill(order)
        self.assertEqual(bill.globalheal_finance_approval_state, "approved")
        supplier_payment = self._register_payment(
            bill, reason="Approved settlement of matched medical purchase"
        )
        self.assertEqual(supplier_payment.globalheal_finance_approval_state, "approved")
        self.assertTrue(
            bill.line_ids.filtered(lambda line: line.account_type == "liability_payable").reconciled
        )

        # Supplier -> Input -> Medical Operation -> released stock
        lot = self._new_lot("FULL-CYCLE-LOT-001")
        operation = self._receive_to_medical_operation(order, [(lot, self.quantity)])
        operation.with_user(self.reviewer).action_start_review()
        operation.with_user(self.reviewer).action_approve()
        stock_transfer = operation.picking_id._get_medical_stock_transfer()
        self.assertEqual(operation.state, "approved")
        self.assertEqual(stock_transfer.state, "done")
        self.assertEqual(lot.quality_status, "released")
        self.assertAlmostEqual(
            self._quantity_at(self.warehouse.lot_stock_id, lot), self.quantity
        )
        shipment = order.import_shipment_ids[:1]
        self.assertTrue(shipment)
        self.assertEqual(shipment.picking_id, self._receipt(order))

        # Released inventory -> approved customer sale -> FEFO lot delivery
        sale = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": 2.0,
                            "price_unit": 20.0,
                        }
                    )
                ],
            }
        )
        sale.action_confirm()
        delivery = sale.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "outgoing"
        )[:1]
        delivery.action_assign()
        self.assertEqual(delivery.move_line_ids.lot_id, lot)
        delivery.move_line_ids.write({"quantity": 2.0, "picked": True})
        delivery.move_ids.picked = True
        delivery.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        self.assertEqual(delivery.state, "done")
        self.assertAlmostEqual(sale.order_line.qty_delivered, 2.0)
        self.assertAlmostEqual(
            self._quantity_at(self.warehouse.lot_stock_id, lot), self.quantity - 2.0
        )

        # Delivery -> accounts receivable -> customer receipt and reconciliation
        invoice = sale._create_invoices()
        self.assertAlmostEqual(invoice.invoice_line_ids.quantity, 2.0)
        invoice.action_post()
        customer_payment = self._register_payment(invoice)
        self.assertTrue(
            invoice.line_ids.filtered(lambda line: line.account_type == "asset_receivable").reconciled
        )
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))

        # Accounting integrity, traceability, and management reporting
        self._assert_balanced(
            bill | supplier_payment.move_id | invoice | customer_payment.move_id
        )
        self.assertIn(lot, delivery.move_line_ids.lot_id)
        dashboard = self.env["account.move"].get_globalheal_finance_dashboard()
        self.assertIn("receivables", dashboard)
        self.assertIn("payables", dashboard)
        self.assertIn("month", dashboard)
