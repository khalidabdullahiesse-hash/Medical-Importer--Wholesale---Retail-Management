from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestSaleInventoryRestriction(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        customer_values = {"name": "Inventory Restricted Sale Customer"}
        if "commercial_status" in cls.env["res.partner"]._fields:
            customer_values["commercial_status"] = "active"
        cls.customer = cls.env["res.partner"].create(customer_values)
        stocked_values = {
            "name": "Stocked Sales Medicine",
            "is_storable": True,
            "tracking": "none",
            "use_expiration_date": False,
            "list_price": 42.0,
            "standard_price": 20.0,
        }
        if "medical_pricing_state" in cls.env["product.product"]._fields:
            stocked_values.update(
                {
                    "medical_pricing_state": "approved",
                    "medical_cost_source": "TEST-INVENTORY-RECEIPT",
                }
            )
        cls.stocked_product = cls.env["product.product"].create(stocked_values)
        cls.empty_product = cls.env["product.product"].create(
            {
                "name": "Empty Sales Medicine",
                "is_storable": True,
                "tracking": "none",
                "use_expiration_date": False,
                "list_price": 20.0,
            }
        )
        cls.service_product = cls.env["product.product"].create(
            {
                "name": "Non-inventory Sales Service",
                "is_storable": False,
                "list_price": 15.0,
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)],
            limit=1,
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.stocked_product,
            cls.warehouse.lot_stock_id,
            5.0,
        )

    def _new_order(self):
        return self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "warehouse_id": self.warehouse.id,
            }
        )

    def test_selector_contains_only_products_available_in_warehouse(self):
        order = self._new_order()

        self.assertIn(self.stocked_product, order.available_inventory_product_ids)
        self.assertNotIn(self.empty_product, order.available_inventory_product_ids)
        self.assertNotIn(self.service_product, order.available_inventory_product_ids)

    def test_server_search_filters_current_sales_selector(self):
        selector_products = self.env["product.template"].with_context(
            medical_sale_inventory_only=True,
            warehouse_id=self.warehouse.id,
        ).search([])

        self.assertIn(
            self.stocked_product.product_tmpl_id,
            selector_products,
        )
        self.assertNotIn(self.empty_product.product_tmpl_id, selector_products)
        self.assertNotIn(self.service_product.product_tmpl_id, selector_products)

    def test_server_search_filters_cached_sales_selector(self):
        selector_products = self.env["product.template"].with_context(
            default_list_price=0.0,
            default_uom_id=False,
            partner_id=self.customer.id,
        ).search([])

        self.assertIn(
            self.stocked_product.product_tmpl_id,
            selector_products,
        )
        self.assertNotIn(self.empty_product.product_tmpl_id, selector_products)
        self.assertNotIn(self.service_product.product_tmpl_id, selector_products)

    def test_normal_product_search_remains_unrestricted(self):
        normal_products = self.env["product.template"].search(
            [
                (
                    "id",
                    "in",
                    (
                        self.stocked_product
                        | self.empty_product
                        | self.service_product
                    ).product_tmpl_id.ids,
                )
            ]
        )

        self.assertEqual(len(normal_products), 3)

    def test_line_fetches_available_quantity_and_selling_price(self):
        order = self._new_order()
        line = self.env["sale.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.stocked_product.id,
                "product_uom_qty": 2.0,
            }
        )

        self.assertEqual(line.free_qty_today, 5.0)
        self.assertEqual(line.price_unit, 42.0)

    def test_product_without_stock_is_rejected(self):
        order = self._new_order()

        with self.assertRaisesRegex(ValidationError, "no available stock"):
            self.env["sale.order.line"].create(
                {
                    "order_id": order.id,
                    "product_id": self.empty_product.id,
                    "product_uom_qty": 1.0,
                }
            )

    def test_non_inventory_product_is_rejected(self):
        order = self._new_order()

        with self.assertRaisesRegex(ValidationError, "not an inventory product"):
            self.env["sale.order.line"].create(
                {
                    "order_id": order.id,
                    "product_id": self.service_product.id,
                    "product_uom_qty": 1.0,
                }
            )

    def test_total_ordered_quantity_cannot_exceed_available_stock(self):
        order = self._new_order()
        self.env["sale.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.stocked_product.id,
                "product_uom_qty": 3.0,
            }
        )

        with self.assertRaisesRegex(ValidationError, "greater than the stock available"):
            self.env["sale.order.line"].create(
                {
                    "order_id": order.id,
                    "product_id": self.stocked_product.id,
                    "product_uom_qty": 3.0,
                }
            )

    def test_confirmation_rechecks_latest_stock(self):
        order = self._new_order()
        self.env["sale.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.stocked_product.id,
                "product_uom_qty": 5.0,
            }
        )
        self.env["stock.quant"]._update_available_quantity(
            self.stocked_product,
            self.warehouse.lot_stock_id,
            -1.0,
        )

        with self.assertRaisesRegex(ValidationError, "greater than the stock available"):
            order.action_confirm()

    def test_salesperson_sees_in_transit_quantity_and_arrival(self):
        arrival_date = fields.Date.today() + timedelta(days=14)
        supplier = self.env["res.partner"].create({"name": "Transit Supplier"})
        shipment = self.env["medical.import.shipment"].create(
            {
                "supplier_id": supplier.id,
                "expected_arrival_date": arrival_date,
                "state": "in_transit",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.empty_product.id,
                            "quantity": 12.0,
                            "uom_id": self.empty_product.uom_id.id,
                            "batch_number": "TRANSIT-001",
                            "expiry_date": fields.Date.today()
                            + timedelta(days=365),
                        },
                    )
                ],
            }
        )
        salesperson = self.env["res.users"].create(
            {
                "name": "Transit Salesperson",
                "login": "transit-salesperson",
                "group_ids": [
                    (
                        6,
                        0,
                        [self.env.ref("sales_team.group_sale_salesman").id],
                    )
                ],
            }
        )

        with self.assertRaises(AccessError):
            shipment.with_user(salesperson).read(["line_ids"])

        product = self.empty_product.product_tmpl_id.with_user(salesperson)
        self.assertEqual(product.in_transit_qty, 12.0)
        self.assertEqual(product.next_transit_arrival_date, arrival_date)
        self.assertIn(
            product,
            self.env["product.template"].with_user(salesperson).search(
                [("has_in_transit", "=", True)]
            ),
        )

        order = self._new_order()
        self.assertNotIn(self.empty_product, order.available_inventory_product_ids)

        shipment.state = "customs"
        self.assertEqual(product.in_transit_qty, 0.0)
        self.assertFalse(product.next_transit_arrival_date)
        self.assertNotIn(
            product,
            self.env["product.template"].with_user(salesperson).search(
                [("has_in_transit", "=", True)]
            ),
        )
