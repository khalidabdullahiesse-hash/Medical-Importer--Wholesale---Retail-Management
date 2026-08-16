from odoo import Command, fields
from odoo.exceptions import ValidationError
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
        if "globalheal_landed_cost_ids" in shipment._fields:
            self.assertAlmostEqual(line.globalheal_goods_cost, 100.0)
            self.assertAlmostEqual(line.globalheal_allocated_freight, 20.0)
            self.assertAlmostEqual(line.globalheal_unit_landed_cost, 12.0)
            self.assertEqual(cost.state, "draft")
        else:
            self.assertAlmostEqual(line.medical_goods_cost, 100.0)
            self.assertAlmostEqual(line.medical_allocated_freight, 20.0)
            self.assertAlmostEqual(line.medical_unit_landed_cost, 12.0)
            cost.button_validate()
            self.assertEqual(cost.state, "done")
            self.assertEqual(product.medical_cost_source, cost.display_name)

    def test_close_converts_standard_cost_and_creates_only_one_draft_cost(self):
        company = self.env.company
        company.medical_auto_create_shipment_landed_cost = True
        if "globalheal_auto_create_shipment_landed_cost" in company._fields:
            company.globalheal_auto_create_shipment_landed_cost = True
        product = self.env["product.product"].create(
            {
                "name": "Simple Cost Chain Medicine",
                "is_storable": True,
                "tracking": "none",
                "use_expiration_date": False,
                "standard_price": 10.0,
            }
        )
        vendor = self.env["res.partner"].create(
            {"name": "Simple Cost Chain Vendor", "supplier_rank": 1}
        )
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)], limit=1
        )
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": warehouse.in_type_id.id,
                "location_id": warehouse.in_type_id.default_location_src_id.id,
                "location_dest_id": warehouse.lot_stock_id.id,
            }
        )
        self.env["stock.move"].create(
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
        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "picking_type_id": warehouse.in_type_id.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "product_qty": 10.0,
                            "product_uom_id": product.uom_id.id,
                            "price_unit": 10.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )
        shipment = self.env["medical.import.shipment"].create(
            {
                "supplier_id": vendor.id,
                "purchase_id": purchase.id,
                "state": "released",
                "currency_id": company.currency_id.id,
                "freight_cost": 20.0,
                "country_of_origin_id": self.env.ref("base.ke").id,
                "transport_mode": "air",
                "airway_bill": "COST-CHAIN-AWB",
                "freight_forwarder_id": vendor.id,
                "departure_date": "2026-07-01",
                "expected_arrival_date": "2026-07-10",
                "arrival_date": "2026-07-10",
                "commercial_invoice": "COST-CHAIN-CI",
                "clearing_agent_id": vendor.id,
                "import_permit_number": "COST-CHAIN-PERMIT",
                "permit_issue_date": "2026-06-01",
                "permit_expiry_date": "2027-06-01",
                "customs_entry_number": "COST-CHAIN-CUSTOMS",
                "customs_clearance_date": "2026-07-11",
                "landed_costs_confirmed": True,
                "document_ids": [
                    Command.create(
                        {
                            "name": "Cost Chain Import Permit",
                            "document_type": "import_permit",
                        }
                    )
                ],
                "line_ids": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "quantity": 10.0,
                            "uom_id": product.uom_id.id,
                            "unit_price": 10.0,
                            "batch_number": "COST-CHAIN-BATCH",
                            "manufacturing_date": "2026-01-01",
                            "expiry_date": "2027-12-31",
                            "coa_received": True,
                            "registration_verified": True,
                        }
                    )
                ],
            }
        )
        shipment.picking_id = picking

        shipment.action_close_shipment()

        import_category = self.env.ref(
            "medical_import_management.product_category_medical_import"
        ).with_company(company)
        self.assertEqual(product.categ_id, import_category)
        self.assertEqual(product.cost_method, "average")
        self.assertEqual(picking.state, "done")
        self.assertEqual(shipment.state, "closed")
        canonical_costs = (
            shipment.globalheal_landed_cost_ids
            if "globalheal_landed_cost_ids" in shipment._fields
            else shipment.medical_landed_cost_ids
        )
        self.assertEqual(len(canonical_costs), 1)
        self.assertEqual(canonical_costs.state, "draft")
        if "globalheal_landed_cost_ids" in shipment._fields:
            self.assertFalse(shipment.medical_landed_cost_ids)

    def test_landed_cost_cannot_be_calculated_before_close(self):
        shipment = self.env["medical.import.shipment"].new({"state": "released"})
        with self.assertRaisesRegex(ValidationError, "Close the shipment first"):
            shipment._medical_create_landed_cost()
