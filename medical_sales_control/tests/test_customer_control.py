from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestMedicalSalesCustomerControl(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create(
            {"name": "Pending Medical Customer", "commercial_status": "draft"}
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Customer Control Medicine",
                "is_storable": True,
                "tracking": "none",
                "use_expiration_date": False,
                "list_price": 10.0,
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product, cls.warehouse.lot_stock_id, 10.0
        )
        cls.tracked_product = cls.env["product.product"].create(
            {
                "name": "Released Batch Medicine",
                "is_storable": True,
                "tracking": "lot",
                "use_expiration_date": True,
                "expiration_time": 365,
                "list_price": 20.0,
            }
        )
        cls.released_lot = cls.env["stock.lot"].create(
            {
                "name": "RELEASED-SHORT",
                "product_id": cls.tracked_product.id,
                "quality_status": "released",
                "expiration_date": fields.Datetime.add(fields.Datetime.now(), days=30),
            }
        )
        cls.quarantine_lot = cls.env["stock.lot"].create(
            {
                "name": "QUARANTINE-EARLIER",
                "product_id": cls.tracked_product.id,
                "quality_status": "quarantine",
                "expiration_date": fields.Datetime.add(fields.Datetime.now(), days=10),
            }
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.tracked_product, cls.warehouse.lot_stock_id, 5.0, lot_id=cls.released_lot
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.tracked_product, cls.warehouse.lot_stock_id, 5.0, lot_id=cls.quarantine_lot
        )

    def _order(self):
        return self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
            }
        )

    def test_unapproved_customer_is_blocked(self):
        with self.assertRaisesRegex(ValidationError, "not approved"):
            self._order().action_confirm()

    def test_active_customer_can_confirm(self):
        self.customer.commercial_status = "active"
        order = self._order()
        order.action_confirm()
        self.assertEqual(order.state, "sale")

    def test_expired_license_blocks_confirmation(self):
        self.customer.write(
            {
                "commercial_status": "active",
                "pharmacy_license_expiry": fields.Date.today() - timedelta(days=1),
            }
        )
        with self.assertRaisesRegex(ValidationError, "expired commercial documents"):
            self._order().action_confirm()

    def test_order_calculates_commercial_metrics(self):
        self.customer.commercial_status = "active"
        self.product.standard_price = 6.0
        order = self._order()
        line = order.order_line
        line.discount = 20.0
        self.assertEqual(order.highest_discount_percentage, 20.0)
        self.assertTrue(order.discount_approval_required)
        self.assertAlmostEqual(line.gross_profit, 2.0)
        self.assertAlmostEqual(order.margin_percentage, 25.0)

    def test_over_credit_order_requires_approval(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        order = self._order()
        self.assertTrue(order.credit_approval_required)
        with self.assertRaisesRegex(ValidationError, "Commercial approval is required"):
            order.action_confirm()

    def test_submission_creates_required_approval_records(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        order = self._order()
        order.approval_request_reason = "Essential medicine order"
        order.action_submit_commercial_approval()
        self.assertEqual(order.commercial_approval_state, "pending")
        self.assertIn("credit", order.approval_ids.mapped("approval_type"))

    def test_approved_credit_override_allows_confirmation(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self._order()
        order.approval_request_reason = "Hospital emergency requirement"
        order.action_submit_commercial_approval()
        order.approval_ids.action_approve()
        self.assertEqual(order.commercial_approval_state, "approved")
        order.action_confirm()
        self.assertEqual(order.state, "sale")

    def test_line_change_expires_approval(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self._order()
        order.approval_request_reason = "Approved exception"
        order.action_submit_commercial_approval()
        order.approval_ids.action_approve()
        order.order_line.product_uom_qty = 2
        self.assertEqual(order.commercial_approval_state, "expired")

    def test_prediction_uses_released_warehouse_batch(self):
        self.customer.commercial_status = "active"
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [
                    (0, 0, {"product_id": self.tracked_product.id, "product_uom_qty": 1})
                ],
            }
        )
        self.assertEqual(order.order_line.predicted_lot_id, self.released_lot)
        self.assertTrue(order.short_expiry_approval_required)
        self.assertNotEqual(order.order_line.predicted_lot_id, self.quarantine_lot)

    def test_medical_return_requires_approval(self):
        self.customer.commercial_status = "active"
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self._order()
        medical_return = self.env["medical.sale.return"].create(
            {
                "order_id": order.id,
                "reason": "Damaged package",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.tracked_product.id,
                            "lot_id": self.released_lot.id,
                            "quantity": 1.0,
                            "condition": "damaged",
                        },
                    )
                ],
            }
        )
        medical_return.action_submit()
        self.assertEqual(medical_return.state, "pending")
        medical_return.action_approve()
        self.assertEqual(medical_return.state, "approved")
        self.assertEqual(medical_return.approval_id.state, "approved")

    def test_medical_return_starts_only_after_delivery(self):
        self.customer.commercial_status = "active"
        order = self._order()
        with self.assertRaisesRegex(ValidationError, "Complete a customer delivery"):
            order.action_start_medical_return()

    def test_sales_dashboard_returns_all_sections(self):
        dashboard = self.env["sale.order"].get_medical_sales_dashboard()
        self.assertIn("attention", dashboard)
        self.assertIn("commercial", dashboard)
        self.assertIn("credit", dashboard)
        self.assertIn("operations", dashboard)
        self.assertIn("recent_orders", dashboard)
        self.assertEqual(dashboard["currency_id"], self.env.company.currency_id.id)
