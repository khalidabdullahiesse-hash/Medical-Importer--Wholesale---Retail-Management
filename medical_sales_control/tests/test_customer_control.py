from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval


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
                "tracking": "none",
                "use_expiration_date": False,
                "list_price": 10.0,
                "standard_price": 6.0,
                "medical_pricing_state": "approved",
                "medical_cost_source": "TEST-RECEIPT-001",
            }
        )
        # Odoo 19 initializes a new variant as consumable; switch it explicitly
        # after creation, as done by Odoo's own stock tests.
        cls.product.is_storable = True
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product, cls.warehouse.lot_stock_id, 10.0
        )
        cls.tracked_product = cls.env["product.product"].create(
            {
                "name": "Released Batch Medicine",
                "tracking": "lot",
                "use_expiration_date": True,
                "expiration_time": 365,
                "list_price": 20.0,
                "standard_price": 10.0,
                "medical_pricing_state": "approved",
                "medical_cost_source": "TEST-RECEIPT-002",
            }
        )
        cls.tracked_product.is_storable = True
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

    def _complete_tracked_delivery(self):
        """Create an approved order and deliver its released batch."""
        self.customer.commercial_status = "active"
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.tracked_product.id,
                            "product_uom_qty": 1,
                        },
                    )
                ],
            }
        )
        if order._required_approval_types():
            order.approval_request_reason = "Required batch release"
            order.action_submit_commercial_approval()
            order.approval_ids.filtered("is_current").action_approve()
        order.action_confirm()
        picking = order.picking_ids.filtered(
            lambda record: record.picking_type_code == "outgoing"
        )[:1]
        picking.action_assign()
        for move_line in picking.move_line_ids:
            move_line.write({"quantity": 1.0, "picked": True})
        picking.move_ids.picked = True
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        return order, picking

    def test_unapproved_customer_is_blocked(self):
        with self.assertRaisesRegex(ValidationError, "not approved"):
            self._order().action_confirm()

    def test_submitted_rank_zero_customer_appears_in_pending_queue(self):
        self.assertEqual(self.customer.customer_rank, 0)

        self.customer.action_submit_commercial_approval()

        action = self.env.ref(
            "medical_sales_control.action_medical_sales_pending_customers"
        )
        pending_customers = self.env["res.partner"].search(safe_eval(action.domain))
        self.assertIn(self.customer, pending_customers)
        dashboard = self.env["sale.order"].get_medical_sales_dashboard()
        self.assertGreaterEqual(dashboard["attention"]["pending_customers"], 1)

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

    def test_cost_snapshot_does_not_change_with_product_cost(self):
        self.customer.commercial_status = "active"
        order = self._order()
        self.assertAlmostEqual(order.order_line.unit_cost, 6.0)

        self.product.standard_price = 8.0

        self.assertAlmostEqual(order.order_line.unit_cost, 6.0)
        self.assertEqual(self.product.medical_pricing_state, "expired")

    def test_below_floor_price_requires_approval(self):
        self.customer.commercial_status = "active"
        order = self._order()
        order.order_line.write(
            {"price_unit": 6.5, "manual_price_override_reason": "Competitive quotation"}
        )
        self.assertTrue(order.order_line.below_price_floor)
        self.assertTrue(order.price_floor_approval_required)
        self.assertIn("price_floor", order._required_approval_types())

    def test_maximum_retail_price_exception_requires_approval(self):
        self.customer.commercial_status = "active"
        self.product.max_retail_price = 9.0
        self.product.with_context(skip_medical_price_expiry=True).medical_pricing_state = "approved"
        order = self._order()
        self.assertTrue(order.order_line.mrp_exceeded)
        self.assertTrue(order.mrp_exception_approval_required)

    def test_missing_landed_cost_blocks_confirmation(self):
        self.customer.commercial_status = "active"
        self.product.standard_price = 0.0
        self.product.with_context(skip_medical_price_expiry=True).medical_pricing_state = "approved"
        order = self._order()
        with self.assertRaisesRegex(ValidationError, "no approved landed cost"):
            order.action_confirm()

    def test_unapproved_product_pricing_blocks_confirmation(self):
        self.customer.commercial_status = "active"
        self.product.medical_pricing_state = "draft"
        with self.assertRaisesRegex(ValidationError, "does not have approved pricing"):
            self._order().action_confirm()

    def test_channel_pricelist_is_assigned_and_enforced(self):
        self.env.company.action_generate_medical_pricelists()
        self.customer.write({"commercial_status": "active", "sales_channel": "retail"})
        self.customer._assign_medical_channel_pricelist()
        self.assertEqual(
            self.customer.property_product_pricelist,
            self.env.company.medical_retail_pricelist_id,
        )
        order = self._order()
        order.pricelist_id = self.env.company.medical_wholesale_pricelist_id
        with self.assertRaisesRegex(ValidationError, "must use"):
            order.action_confirm()

    def test_pricing_approval_workflow(self):
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        self.product.medical_pricing_state = "draft"
        self.product.action_submit_medical_pricing()
        self.assertEqual(self.product.medical_pricing_state, "pending")
        self.product.action_approve_medical_pricing()
        self.assertEqual(self.product.medical_pricing_state, "approved")
        self.assertEqual(self.product.medical_price_approved_by_id, self.env.user)

    def test_product_markup_calculates_and_applies_sales_price(self):
        self.product.write({"standard_price": 100.0, "medical_price_markup_percentage": 25.0})
        self.assertAlmostEqual(self.product.medical_suggested_sales_price, 125.0)
        self.assertAlmostEqual(self.product.medical_suggested_margin, 20.0)

        self.product.action_apply_medical_price_markup()

        self.assertAlmostEqual(self.product.list_price, 125.0)
        self.assertEqual(self.product.medical_pricing_state, "expired")

    def test_product_cost_and_markup_are_filled_automatically(self):
        self.env.company.medical_default_cost_markup_percentage = 30.0
        product = self.env["product.product"].create(
            {
                "name": "Automatically Priced Medicine",
                "tracking": "none",
                "use_expiration_date": False,
                "standard_price": 100.0,
                "list_price": 1.0,
            }
        )

        self.assertAlmostEqual(product.medical_price_markup_percentage, 30.0)
        self.assertAlmostEqual(product.medical_suggested_sales_price, 130.0)
        self.assertEqual(product.medical_cost_effective_date, fields.Date.today())
        self.assertTrue(product.medical_cost_source)

        product.standard_price = 120.0
        self.assertAlmostEqual(product.medical_suggested_sales_price, 156.0)
        self.assertEqual(product.medical_cost_effective_date, fields.Date.today())

    def test_over_credit_order_requires_approval(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        order = self._order()
        self.assertTrue(order.credit_approval_required)
        self.assertEqual(order.commercial_approval_state, "required")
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

    def test_rejected_approval_can_be_reconsidered(self):
        self.customer.write({"commercial_status": "active", "payment_credit_limit": 5.0})
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self._order()
        order.approval_request_reason = "First commercial review"
        order.action_submit_commercial_approval()
        rejected = order.approval_ids.filtered("is_current")
        rejected.action_reject()
        self.assertEqual(order.commercial_approval_state, "rejected")

        order.approval_request_reason = "Reconsider with additional justification"
        order.action_submit_commercial_approval()
        current = order.approval_ids.filtered("is_current")
        self.assertTrue(rejected)
        self.assertEqual(rejected.state, "rejected")
        self.assertFalse(rejected.is_current)
        self.assertEqual(order.commercial_approval_state, "pending")

        current.action_approve()
        self.assertEqual(order.commercial_approval_state, "approved")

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
        order, picking = self._complete_tracked_delivery()
        medical_return = self.env["medical.sale.return"].create(
            {
                "order_id": order.id,
                "original_picking_id": picking.id,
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

    def test_return_without_delivery_cannot_progress_or_receive_stock(self):
        self.customer.commercial_status = "active"
        self.env.user.group_ids |= self.env.ref(
            "medical_sales_control.group_medical_sales_commercial_approver"
        )
        order = self._order()
        medical_return = self.env["medical.sale.return"].create(
            {
                "order_id": order.id,
                "reason": "Invalid return without delivery",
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
        with self.assertRaisesRegex(ValidationError, "completed customer delivery"):
            medical_return.action_submit()

        approval = self.env["medical.sale.approval"].create(
            {
                "order_id": order.id,
                "return_id": medical_return.id,
                "approval_type": "return",
                "reason": medical_return.reason,
            }
        )
        medical_return.write({"state": "pending", "approval_id": approval.id})
        with self.assertRaisesRegex(ValidationError, "completed customer delivery"):
            medical_return.action_approve()

        medical_return.state = "approved"
        quarantine_quantity = self.env["stock.quant"]._get_available_quantity(
            self.tracked_product,
            self.warehouse.wh_qc_stock_loc_id,
            lot_id=self.released_lot,
        )
        with self.assertRaisesRegex(ValidationError, "completed customer delivery"):
            medical_return.action_receive_to_quarantine()
        self.assertFalse(medical_return.return_picking_id)
        self.assertEqual(medical_return.state, "approved")
        self.assertEqual(
            self.env["stock.quant"]._get_available_quantity(
                self.tracked_product,
                self.warehouse.wh_qc_stock_loc_id,
                lot_id=self.released_lot,
            ),
            quarantine_quantity,
        )

    def test_sales_dashboard_returns_all_sections(self):
        dashboard = self.env["sale.order"].get_medical_sales_dashboard()
        self.assertIn("attention", dashboard)
        self.assertIn("commercial", dashboard)
        self.assertIn("credit", dashboard)
        self.assertIn("operations", dashboard)
        self.assertIn("recent_orders", dashboard)
        self.assertEqual(dashboard["currency_id"], self.env.company.currency_id.id)
