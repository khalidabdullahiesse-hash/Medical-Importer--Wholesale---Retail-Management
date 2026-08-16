from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestShipmentWorkflow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "globalheal_vendor_bill_approval_threshold" in cls.env.company._fields:
            cls.env.company.write(
                {
                    "globalheal_vendor_bill_approval_threshold": 1_000_000_000.0,
                    "globalheal_payment_approval_threshold": 1_000_000_000.0,
                }
            )
        cls.supplier = cls.env["res.partner"].create(
            {"name": "Shipment Workflow Supplier", "supplier_rank": 1}
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Shipment Workflow Medicine",
                "is_storable": True,
                "tracking": "none",
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].create(
            {"name": "Shipment Workflow Warehouse", "code": "SWW"}
        )

    def _create_purchase_order(self, quantity=10.0):
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.supplier.id,
                "picking_type_id": self.warehouse.in_type_id.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": self.product.display_name,
                            "product_qty": quantity,
                            "product_uom_id": self.product.uom_id.id,
                            "price_unit": 10.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )
        order.button_confirm()
        return order

    def _receipt(self, order):
        return order.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
        )[:1]

    def _quantity_at(self, location):
        return sum(
            self.env["stock.quant"].search(
                [
                    ("product_id", "=", self.product.id),
                    ("location_id", "=", location.id),
                ]
            ).mapped("quantity")
        )

    def _create_invoice(self, order, move_type="in_invoice", quantity=None):
        line = order.order_line[:1]
        invoice = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": order.partner_id.id,
                "invoice_date": "2026-07-13",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": line.product_id.id,
                            "purchase_line_id": line.id,
                            "quantity": quantity or line.product_qty,
                            "price_unit": line.price_unit,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        return invoice

    def _create_shipment(self, order=None, state="draft", picking=None):
        if order and order.import_shipment_ids:
            shipment = order.import_shipment_ids[:1]
            values = {"state": state}
            if picking is not None:
                values["picking_id"] = picking.id
            shipment.write(values)
        else:
            values = {
                "supplier_id": (order.partner_id if order else self.supplier).id,
                "state": state,
                "picking_id": picking.id if picking else False,
            }
            if order:
                values.update(
                    {
                        "purchase_id": order.id,
                        "purchase_order_ids": [Command.link(order.id)],
                    }
                )
            shipment = self.env["medical.import.shipment"].create(values)
        if order:
            shipment.write(
                {
                    "country_of_origin_id": self.env.ref("base.ke").id,
                    "transport_mode": "air",
                    "airway_bill": "TEST-AWB-001",
                    "freight_forwarder_id": self.supplier.id,
                    "departure_date": "2026-07-01",
                    "expected_arrival_date": "2026-07-10",
                    "arrival_date": "2026-07-10",
                    "commercial_invoice": "TEST-CI-001",
                    "clearing_agent_id": self.supplier.id,
                    "import_permit_number": "TEST-PERMIT-001",
                    "permit_issue_date": "2026-06-01",
                    "permit_expiry_date": "2027-06-01",
                    "customs_entry_number": "TEST-CUSTOMS-001",
                    "customs_clearance_date": "2026-07-11",
                    "landed_costs_confirmed": True,
                    "document_ids": [
                        Command.create(
                            {
                                "name": "Test Import Permit",
                                "document_type": "import_permit",
                                "reference": "TEST-PERMIT-001",
                            }
                        )
                    ],
                }
            )
            shipment.line_ids.write(
                {
                    "batch_number": "TEST-BATCH-001",
                    "manufacturing_date": "2026-01-01",
                    "expiry_date": "2027-12-31",
                    "coa_received": True,
                    "registration_verified": True,
                }
            )
        return shipment

    def _messages_for(self, record):
        return self.env["mail.message"].search(
            [("model", "=", record._name), ("res_id", "=", record.id)]
        )

    def _set_full_done_quantity(self, picking):
        picking.action_assign()
        quantity_field = (
            "quantity_done"
            if "quantity_done" in picking.move_ids._fields
            else "quantity"
        )
        for move in picking.move_ids:
            move[quantity_field] = move.product_uom_qty

    def test_paid_bill_reuses_confirmation_shipment(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        confirmation_shipment = order.import_shipment_ids
        bill = self._create_invoice(order)

        bill.write({"payment_state": "paid"})
        shipment = self.env["medical.import.shipment"].search(
            [("purchase_id", "=", order.id)]
        )

        self.assertEqual(len(shipment), 1)
        self.assertEqual(shipment, confirmation_shipment)
        self.assertEqual(shipment.state, "draft")
        self.assertEqual(shipment.purchase_id, order)
        self.assertEqual(shipment.picking_id, receipt)
        self.assertIn(order, shipment.purchase_order_ids)
        self.assertTrue(
            any(
                "created automatically" in (message.body or "")
                for message in self._messages_for(order)
            )
        )

    def test_register_payment_opens_existing_shipment_form(self):
        order = self._create_purchase_order()
        bill = self._create_invoice(order)
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move",
            active_ids=bill.ids,
            dont_redirect_to_payments=True,
        ).create({})

        action = wizard.action_create_payments()
        shipment = self.env["medical.import.shipment"].search(
            [("purchase_id", "=", order.id)]
        )

        self.assertEqual(len(shipment), 1)
        self.assertEqual(action["res_model"], "medical.import.shipment")
        self.assertEqual(action["view_mode"], "form")
        self.assertEqual(action["res_id"], shipment.id)
        self.assertEqual(action["target"], "current")

    def test_partial_payment_does_not_duplicate_shipment(self):
        order = self._create_purchase_order()
        bill = self._create_invoice(order)

        bill.write({"payment_state": "partial"})

        self.assertEqual(
            self.env["medical.import.shipment"].search_count(
                [("purchase_id", "=", order.id)]
            ),
            1,
        )

    def test_reconfirming_payment_does_not_duplicate_shipment(self):
        order = self._create_purchase_order()
        bill = self._create_invoice(order)

        bill.write({"payment_state": "paid"})
        bill.write({"payment_state": "paid"})
        bill.write({"payment_state": "in_payment"})

        self.assertEqual(
            self.env["medical.import.shipment"].search_count(
                [("purchase_id", "=", order.id)]
            ),
            1,
        )

    def test_multiple_partial_invoices_create_only_one_shipment(self):
        order = self._create_purchase_order(quantity=10.0)
        first_bill = self._create_invoice(order, quantity=4.0)
        second_bill = self._create_invoice(order, quantity=6.0)

        first_bill.write({"payment_state": "partial"})
        self.assertEqual(
            self.env["medical.import.shipment"].search_count(
                [("purchase_id", "=", order.id)]
            ),
            1,
        )
        second_bill.write({"payment_state": "in_payment"})
        first_bill.write({"payment_state": "paid"})

        self.assertEqual(
            self.env["medical.import.shipment"].search_count(
                [("purchase_id", "=", order.id)]
            ),
            1,
        )

    def test_non_vendor_bill_move_types_do_not_duplicate_shipment(self):
        for move_type in ("out_invoice", "in_refund"):
            with self.subTest(move_type=move_type):
                order = self._create_purchase_order()
                invoice = self._create_invoice(order, move_type=move_type)
                invoice.write({"payment_state": "paid"})
                self.assertEqual(
                    self.env["medical.import.shipment"].search_count(
                        [("purchase_id", "=", order.id)]
                    ),
                    1,
                )

    def test_next_stage_advances_one_step_and_released_requires_close(self):
        order = self._create_purchase_order()
        shipment = self._create_shipment(order, picking=self._receipt(order))

        for expected_state in ("in_transit", "customs", "quarantine", "released"):
            shipment.action_next_stage()
            self.assertEqual(shipment.state, expected_state)

        with self.assertRaisesRegex(UserError, "cannot advance"):
            shipment.action_next_stage()
        self.assertEqual(shipment.state, "released")

    def test_next_stage_lists_missing_important_data(self):
        shipment = self._create_shipment()

        with self.assertRaises(UserError) as error:
            shipment.action_in_transit()

        self.assertIn("Linked Purchase Order", str(error.exception))
        self.assertIn("Country of Origin", str(error.exception))
        self.assertIn("Shipment Products", str(error.exception))
        self.assertEqual(shipment.state, "draft")

    def test_goods_value_and_purchase_values_are_filled_automatically(self):
        order = self._create_purchase_order(quantity=7.0)
        shipment = order.import_shipment_ids

        self.assertEqual(shipment.currency_id, order.currency_id)
        self.assertEqual(shipment.supplier_id, order.partner_id)
        self.assertEqual(shipment.picking_id, self._receipt(order))
        self.assertAlmostEqual(shipment.goods_value, 70.0)
        self.assertEqual(shipment.total_landed_cost, 70.0)

    def test_close_requires_released_state(self):
        shipment = self._create_shipment()

        with self.assertRaisesRegex(UserError, "Only a released shipment"):
            shipment.action_close_shipment()

    def test_close_requires_linked_picking(self):
        shipment = self._create_shipment(state="released")

        with self.assertRaisesRegex(UserError, "Link a receipt"):
            shipment.action_close_shipment()

    def test_selecting_purchase_auto_links_its_existing_receipt(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        shipment = order.import_shipment_ids

        self.assertIn(order, shipment.purchase_order_ids)
        self.assertEqual(shipment.picking_id, receipt)
        self.assertEqual(shipment.line_ids.product_id, order.order_line.product_id)
        self.assertEqual(shipment.line_ids.quantity, order.order_line.product_qty)

    def test_onchange_purchase_fills_shipment_products(self):
        order = self._create_purchase_order()
        shipment = self.env["medical.import.shipment"].new(
            {"supplier_id": order.partner_id.id}
        )

        shipment.purchase_id = order
        shipment._onchange_purchase_id_link_receipt()

        self.assertEqual(shipment.line_ids.product_id, order.order_line.product_id)
        self.assertEqual(shipment.line_ids.quantity, order.order_line.product_qty)
        self.assertEqual(shipment.line_ids.unit_price, order.order_line.price_unit)
        self.assertEqual(shipment.line_ids.uom_id, order.order_line.product_uom_id)

    def test_close_creates_inventory_lot_from_shipment_batch_dates(self):
        tracked_product = self.env["product.product"].create(
            {
                "name": "Shipment Lot-Date Medicine",
                "is_storable": True,
                "tracking": "lot",
                "use_expiration_date": True,
                "expiration_time": 365,
            }
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.supplier.id,
                "picking_type_id": self.warehouse.in_type_id.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": tracked_product.id,
                            "name": tracked_product.display_name,
                            "product_qty": 8.0,
                            "product_uom_id": tracked_product.uom_id.id,
                            "price_unit": 12.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )
        order.button_confirm()
        shipment = self._create_shipment(
            order, picking=self._receipt(order)
        )
        shipment.line_ids.write(
            {
                "batch_number": "AUTO-BATCH-001",
                "manufacturing_date": "2026-06-01",
                "expiry_date": "2027-06-30",
            }
        )
        shipment.state = "released"

        shipment.action_close_shipment()

        lot = self.env["stock.lot"].search(
            [
                ("name", "=", "AUTO-BATCH-001"),
                ("product_id", "=", tracked_product.id),
            ]
        )
        self.assertEqual(len(lot), 1)
        self.assertEqual(lot.manufacturing_date, fields.Date.to_date("2026-06-01"))
        self.assertEqual(lot.expiration_date.date(), fields.Date.to_date("2027-06-30"))
        self.assertEqual(lot.import_shipment_id, shipment)
        self.assertEqual(shipment.picking_id.move_line_ids.lot_id, lot)
        self.assertEqual(shipment.picking_id.state, "done")

    def test_expiry_date_before_manufacturing_date_is_rejected_on_entry(self):
        order = self._create_purchase_order()
        shipment = self._create_shipment(order, picking=self._receipt(order))

        with self.assertRaisesRegex(
            ValidationError,
            "cannot be before Manufacturing Date",
        ):
            shipment.line_ids.write(
                {
                    "batch_number": "REVERSED-DATES",
                    "manufacturing_date": "2026-07-30",
                    "expiry_date": "2026-07-26",
                }
            )

    def test_near_expiry_confirmation_preserves_batch_and_closes_shipment(self):
        tracked_product = self.env["product.product"].create(
            {
                "name": "Near Expiry Shipment Medicine",
                "is_storable": True,
                "tracking": "lot",
                "use_expiration_date": True,
                "expiration_time": 365,
                "removal_time": 30,
            }
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.supplier.id,
                "picking_type_id": self.warehouse.in_type_id.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": tracked_product.id,
                            "name": tracked_product.display_name,
                            "product_qty": 8.0,
                            "product_uom_id": tracked_product.uom_id.id,
                            "price_unit": 12.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )
        order.button_confirm()
        shipment = self._create_shipment(
            order, picking=self._receipt(order)
        )
        expiry_date = fields.Date.add(fields.Date.today(), days=10)
        shipment.line_ids.write(
            {
                "batch_number": "SUPPLIER-NEAR-EXPIRY",
                "manufacturing_date": fields.Date.today(),
                "expiry_date": expiry_date,
            }
        )
        shipment.state = "released"

        action = shipment.action_close_shipment()

        self.assertEqual(action["res_model"], "expiry.picking.confirmation")
        import_category = self.env.ref(
            "medical_import_management.product_category_medical_import"
        ).with_company(shipment.picking_id.company_id)
        self.assertEqual(tracked_product.categ_id, import_category)
        self.assertEqual(tracked_product.cost_method, "average")
        self.assertEqual(shipment.state, "released")
        self.assertNotEqual(shipment.picking_id.state, "done")
        self.assertEqual(
            shipment.picking_id.move_line_ids.lot_id.name,
            "SUPPLIER-NEAR-EXPIRY",
        )

        wizard = self.env[action["res_model"]].with_context(
            action["context"]
        ).create({})
        wizard.process()

        self.assertEqual(shipment.picking_id.state, "done")
        self.assertEqual(shipment.state, "closed")
        self.assertEqual(tracked_product.cost_method, "average")
        self.assertEqual(
            shipment.picking_id.move_line_ids.lot_id.name,
            "SUPPLIER-NEAR-EXPIRY",
        )

    def test_single_legacy_purchase_tag_auto_links_purchase_and_receipt(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        order.import_shipment_ids.unlink()

        shipment = self.env["medical.import.shipment"].create(
            {
                "supplier_id": order.partner_id.id,
                "purchase_order_ids": [Command.link(order.id)],
                "state": "draft",
            }
        )

        self.assertEqual(shipment.purchase_id, order)
        self.assertEqual(shipment.picking_id, receipt)

    def test_linked_receipt_cannot_be_validated_from_inventory(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        shipment = self._create_shipment(order, state="customs", picking=receipt)
        before_quantity = self._quantity_at(receipt.location_dest_id)
        self._set_full_done_quantity(receipt)

        with self.assertRaisesRegex(
            UserError, "controlled by import shipment"
        ):
            receipt.with_context(
                skip_immediate=True, skip_backorder=True
            ).button_validate()

        self.assertEqual(shipment.state, "customs")
        self.assertNotEqual(receipt.state, "done")
        self.assertEqual(
            self._quantity_at(receipt.location_dest_id), before_quantity
        )

    def test_medical_receipt_is_locked_until_shipment_is_released(self):
        medical_import = self.env["medical.import"].create(
            {"name": "LOCKED-BEFORE-PAYMENT", "supplier_id": self.supplier.id}
        )
        order = self._create_purchase_order()
        order.medical_import_id = medical_import
        receipt = self._receipt(order)
        self._set_full_done_quantity(receipt)

        with self.assertRaisesRegex(UserError, "controlled by import shipment"):
            receipt.with_context(
                skip_immediate=True, skip_backorder=True
            ).button_validate()

        self.assertNotEqual(receipt.state, "done")

    def test_close_fully_validates_receipt_updates_quant_and_posts_message(self):
        category = self.env["product.category"].create(
            {
                "name": "Imported Standard Cost Test",
                "property_cost_method": "standard",
            }
        )
        self.product.categ_id = category
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        shipment = self._create_shipment(order, state="released", picking=receipt)
        before_quantity = self._quantity_at(receipt.location_dest_id)

        action = shipment.action_close_shipment()

        self.assertEqual(category.property_cost_method, "average")
        self.assertEqual(receipt.state, "done", action)
        for move in receipt.move_ids:
            self.assertEqual(move.quantity, move.product_uom_qty)
        self.assertEqual(
            self._quantity_at(receipt.location_dest_id) - before_quantity,
            order.order_line.product_qty,
        )
        self.assertEqual(shipment.state, "closed")
        self.assertTrue(
            any(
                "posted to Inventory" in (message.body or "")
                for message in self._messages_for(shipment)
            )
        )

    def test_closing_already_done_picking_is_idempotent(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        order.import_shipment_ids.unlink()
        self._set_full_done_quantity(receipt)
        receipt.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        before_quantity = self._quantity_at(receipt.location_dest_id)
        shipment = self._create_shipment(order, state="released", picking=receipt)

        shipment.action_close_shipment()

        self.assertEqual(shipment.state, "closed")
        self.assertEqual(receipt.state, "done")
        self.assertEqual(self._quantity_at(receipt.location_dest_id), before_quantity)

    def test_cancelled_po_leaves_existing_shipment_linked(self):
        order = self._create_purchase_order()
        bill = self._create_invoice(order)
        bill.write({"payment_state": "paid"})
        shipment = self.env["medical.import.shipment"].search(
            [("purchase_id", "=", order.id)]
        )

        # Standard Odoo requires related vendor bills to be cancelled first.
        bill.button_draft()
        bill.button_cancel()
        order.button_cancel()

        self.assertEqual(order.state, "cancel")
        self.assertEqual(shipment.state, "draft")
        self.assertEqual(shipment.purchase_id, order)

    def test_partial_done_quantity_is_forced_to_full_receipt(self):
        order = self._create_purchase_order(quantity=10.0)
        receipt = self._receipt(order)
        receipt.action_assign()
        receipt.move_ids.quantity = 3.0
        shipment = self._create_shipment(order, state="released", picking=receipt)

        shipment.action_close_shipment()

        self.assertEqual(receipt.state, "done")
        self.assertEqual(receipt.move_ids.quantity, 10.0)
        self.assertEqual(self._quantity_at(receipt.location_dest_id), 10.0)

    def test_manual_shipment_without_po_cannot_close(self):
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        order.import_shipment_ids.unlink()
        shipment = self._create_shipment(state="released", picking=receipt)

        with self.assertRaisesRegex(UserError, "Linked Purchase Order"):
            shipment.action_close_shipment()

        self.assertFalse(shipment.purchase_id)
        self.assertEqual(shipment.state, "released")
        self.assertNotEqual(receipt.state, "done")
