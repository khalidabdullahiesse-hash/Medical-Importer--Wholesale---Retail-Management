from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "medical_import_management")
class TestAutomaticImportShipment(TransactionCase):
    def test_confirmation_creates_import_shipment(self):
        supplier = self.env["res.partner"].create(
            {"name": "Automatic Shipment Supplier", "supplier_rank": 1}
        )
        products = self.env["product.product"].create(
            [
                {"name": "Automatic Shipment Product A", "expiration_time": 365},
                {"name": "Automatic Shipment Product B", "expiration_time": 365},
            ]
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": supplier.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "product_qty": quantity,
                            "product_uom_id": product.uom_id.id,
                            "price_unit": price,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                    for product, quantity, price in zip(
                        products, (2.0, 3.0), (10.0, 12.0)
                    )
                ],
            }
        )

        order.button_confirm()

        shipment = order.import_shipment_ids
        receipt = order.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
        )[:1]
        self.assertEqual(len(shipment), 1)
        self.assertEqual(shipment.state, "draft")
        self.assertEqual(shipment.purchase_id, order)
        self.assertEqual(shipment.picking_id, receipt)
        self.assertEqual(shipment.line_ids.product_id, order.order_line.product_id)
        self.assertEqual(shipment.line_ids.mapped("quantity"), [2.0, 3.0])
        self.assertEqual(shipment.line_ids.mapped("unit_price"), [10.0, 12.0])

    def test_send_rfq_does_not_create_import_shipment(self):
        supplier = self.env["res.partner"].create(
            {
                "name": "RFQ Automatic Shipment Supplier",
                "supplier_rank": 1,
                "email": "supplier@example.com",
            }
        )
        product = self.env["product.product"].create(
            {"name": "RFQ Automatic Shipment Product", "expiration_time": 365}
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": supplier.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "product_qty": 1.0,
                            "product_uom_id": product.uom_id.id,
                            "price_unit": 5.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )

        order.action_rfq_send()

        self.assertFalse(order.import_shipment_ids)
