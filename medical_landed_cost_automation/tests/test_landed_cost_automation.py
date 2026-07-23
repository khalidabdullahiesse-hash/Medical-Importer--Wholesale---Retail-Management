from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestMedicalLandedCostAutomation(TransactionCase):

    def test_shipment_calculates_and_posts_product_unit_cost(self):
        company = self.env.company
        category = self.env["product.category"].create({"name": "Imported Average Cost"})
        category.property_cost_method = "average"
        product = self.env["product.product"].create(
            {
                "name": "Automated Landed Cost Medicine",
                "categ_id": category.id,
                "tracking": "none",
                "use_expiration_date": False,
                "standard_price": 10.0,
            }
        )
        product.is_storable = True
        vendor = self.env["res.partner"].create({"name": "Import Cost Vendor", "supplier_rank": 1})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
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
                "supplier_id": vendor.id,
                "picking_id": picking.id,
                "state": "closed",
                "currency_id": company.currency_id.id,
                "freight_cost": 20.0,
                "line_ids": [Command.create({
                    "product_id": product.id,
                    "quantity": 10.0,
                    "uom_id": product.uom_id.id,
                    "unit_price": 10.0,
                })],
            }
        )
        cost = shipment._medical_create_landed_cost()
        line = shipment.line_ids
        self.assertAlmostEqual(line.medical_goods_cost, 100.0)
        self.assertAlmostEqual(line.medical_allocated_freight, 20.0)
        self.assertAlmostEqual(line.medical_unit_landed_cost, 12.0)
        cost.button_validate()
        self.assertEqual(cost.state, "done")
        self.assertEqual(product.medical_cost_source, cost.display_name)
