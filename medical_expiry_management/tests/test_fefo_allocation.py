from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestFefoAllocation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.category = cls.env["product.category"].create(
            {
                "name": "FEFO Medical Test",
                "is_medical_category": True,
                "removal_strategy_id": cls.env.ref(
                    "product_expiry.removal_fefo"
                ).id,
            }
        )
        product_values = {
            "name": "FEFO Test Medicine",
            "default_code": "FEFO-TEST",
            "is_storable": True,
            "tracking": "lot",
            "use_expiration_date": True,
            "expiration_time": 120,
            "categ_id": cls.category.id,
            "list_price": 10.0,
            "standard_price": 5.0,
        }
        if "medical_pricing_state" in cls.env["product.product"]._fields:
            product_values.update(
                {
                    "medical_pricing_state": "approved",
                    "medical_cost_source": "TEST-FEFO-RECEIPT",
                }
            )
        cls.product = cls.env["product.product"].create(product_values)
        customer_values = {"name": "FEFO Customer"}
        if "commercial_status" in cls.env["res.partner"]._fields:
            customer_values["commercial_status"] = "active"
        cls.customer = cls.env["res.partner"].create(customer_values)
        cls.stock_location = cls.env.ref("stock.stock_location_stock")
        cls.supplier_location = cls.env.ref("stock.stock_location_suppliers")
        cls.incoming_type = cls.env.ref("stock.picking_type_in")
        cls.lot_a = cls.env["stock.lot"].create(
            {
                "name": "FEFO-LOT-A",
                "product_id": cls.product.id,
                "expiration_date": fields.Datetime.add(fields.Datetime.now(), days=60),
            }
        )
        cls.lot_b = cls.env["stock.lot"].create(
            {
                "name": "FEFO-LOT-B",
                "product_id": cls.product.id,
                "expiration_date": fields.Datetime.add(fields.Datetime.now(), days=10),
            }
        )

        cls._receive_lot(cls.lot_a, 5.0)
        # Lot B is received second so FIFO receipt order would choose Lot A.
        cls._receive_lot(cls.lot_b, 5.0)

    @classmethod
    def _receive_lot(cls, lot, quantity, skip_quarantine=True):
        picking = cls.env["stock.picking"].create(
            {
                "picking_type_id": cls.incoming_type.id,
                "location_id": cls.supplier_location.id,
                "location_dest_id": cls.stock_location.id,
            }
        )
        move = cls.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": cls.product.id,
                "product_uom_qty": quantity,
                "product_uom": cls.product.uom_id.id,
                "location_id": cls.supplier_location.id,
                "location_dest_id": cls.stock_location.id,
            }
        )
        picking.action_confirm()
        move.move_line_ids.unlink()
        cls.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "picking_id": picking.id,
                "product_id": cls.product.id,
                "product_uom_id": cls.product.uom_id.id,
                "location_id": cls.supplier_location.id,
                "location_dest_id": cls.stock_location.id,
                "lot_id": lot.id,
                "quantity": quantity,
                "picked": True,
            }
        )
        move.picked = True
        picking.with_context(
            skip_immediate=True,
            skip_backorder=True,
            skip_expired=True,
            preserve_incoming_lot=True,
            medical_expiry_skip_quarantine=skip_quarantine,
        ).button_validate()
        assert picking.state == "done"
        return picking

    def test_sale_delivery_reserves_earliest_expiring_lot(self):
        if "commercial_status" in self.customer._fields:
            self.lot_a.action_release()
            self.lot_b.action_release()
            self.env.company.medical_short_expiry_days = 0
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": 4.0,
                            "price_unit": 10.0,
                        },
                    )
                ],
            }
        )
        sale_line = order.order_line
        self.assertEqual(sale_line.predicted_lot_id, self.lot_b)
        self.assertEqual(
            sale_line.predicted_expiry_date,
            fields.Date.context_today(self) + timedelta(days=10),
        )
        self.assertEqual(sale_line.days_to_expiry, 10)
        self.assertEqual(sale_line.expiry_urgency, "critical")
        order.action_confirm()

        delivery = order.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "outgoing"
        )
        delivery.action_assign()
        reserved_lines = delivery.move_line_ids.filtered(
            lambda line: line.product_id == self.product and line.lot_id
        )

        self.assertTrue(reserved_lines, "The delivery should reserve tracked stock")
        self.assertEqual(reserved_lines.lot_id, self.lot_b)
        self.assertNotIn(self.lot_a, reserved_lines.lot_id)
        self.assertEqual(reserved_lines.days_to_expiry, 10)
        self.assertEqual(reserved_lines.expiry_urgency, "critical")

    def test_receipt_expiry_status_is_not_overridden_by_quality_quarantine(self):
        """Expiry status must describe shelf life, not the lot QC workflow."""
        soon_picking = self.env["stock.picking"].search(
            [("move_line_ids.lot_id", "=", self.lot_b.id)], limit=1
        )
        healthy_picking = self.env["stock.picking"].search(
            [("move_line_ids.lot_id", "=", self.lot_a.id)], limit=1
        )

        self.assertEqual(self.lot_a.quality_status, "quarantine")
        self.assertEqual(self.lot_b.quality_status, "quarantine")
        self.assertEqual(soon_picking.expiry_status, "expiring_soon")
        self.assertEqual(healthy_picking.expiry_status, "healthy")

        self.lot_b.expiration_date = fields.Datetime.subtract(
            fields.Datetime.now(), days=1
        )
        self.assertEqual(soon_picking.expiry_status, "expired")

    def test_receipt_routes_expiry_issues_to_quarantine(self):
        """Only healthy lots remain in Stock after a direct receipt."""
        healthy_lot = self.env["stock.lot"].create(
            {
                "name": "HEALTHY-STOCK-LOT",
                "product_id": self.product.id,
                "expiration_date": fields.Datetime.add(
                    fields.Datetime.now(), days=90
                ),
            }
        )
        short_lot = self.env["stock.lot"].create(
            {
                "name": "SHORT-DATED-QUARANTINE-LOT",
                "product_id": self.product.id,
                "expiration_date": fields.Datetime.add(
                    fields.Datetime.now(), days=10
                ),
            }
        )
        expired_lot = self.env["stock.lot"].create(
            {
                "name": "EXPIRED-QUARANTINE-LOT",
                "product_id": self.product.id,
                "expiration_date": fields.Datetime.subtract(
                    fields.Datetime.now(), days=1
                ),
            }
        )

        healthy_receipt = self._receive_lot(
            healthy_lot, 2.0, skip_quarantine=False
        )
        short_receipt = self._receive_lot(short_lot, 2.0, skip_quarantine=False)
        expired_receipt = self._receive_lot(
            expired_lot, 2.0, skip_quarantine=False
        )

        quarantine_location = self.incoming_type.warehouse_id.wh_qc_stock_loc_id
        quant_model = self.env["stock.quant"]
        self.assertEqual(healthy_lot.quality_status, "released")
        self.assertEqual(short_lot.quality_status, "quarantine")
        self.assertEqual(expired_lot.quality_status, "quarantine")
        self.assertEqual(healthy_receipt.expiry_quarantine_count, 0)
        self.assertEqual(short_receipt.expiry_quarantine_count, 1)
        self.assertEqual(expired_receipt.expiry_quarantine_count, 1)
        self.assertEqual(
            short_receipt.expiry_quarantine_picking_ids.location_dest_id,
            quarantine_location,
        )
        self.assertEqual(
            short_receipt.expiry_quarantine_picking_ids.expiry_quarantine_source_id,
            short_receipt,
        )
        self.assertEqual(
            quant_model._get_available_quantity(
                self.product, self.stock_location, lot_id=healthy_lot
            ),
            2.0,
        )
        self.assertEqual(
            sum(
                quant_model.search(
                    [
                        ("product_id", "=", self.product.id),
                        ("location_id", "=", quarantine_location.id),
                        ("lot_id", "=", short_lot.id),
                    ]
                ).mapped("quantity")
            ),
            2.0,
        )
        self.assertEqual(
            sum(
                quant_model.search(
                    [
                        ("product_id", "=", self.product.id),
                        ("location_id", "=", quarantine_location.id),
                        ("lot_id", "=", expired_lot.id),
                    ]
                ).mapped("quantity")
            ),
            2.0,
        )

    def test_expiry_urgency_boundaries(self):
        today = fields.Date.context_today(self)
        cases = [
            (None, False, "none"),
            (30, 30, "critical"),
            (31, 31, "warning"),
            (90, 90, "warning"),
            (91, 91, "ok"),
        ]
        for offset, expected_days, expected_urgency in cases:
            with self.subTest(offset=offset):
                line = self.env["sale.order.line"].new({})
                line.expiry_date = (
                    today + timedelta(days=offset) if offset is not None else False
                )
                line.predicted_expiry_date = False
                line._compute_days_to_expiry()
                line._compute_expiry_urgency()
                self.assertEqual(line.days_to_expiry, expected_days)
                self.assertEqual(line.expiry_urgency, expected_urgency)

    def test_new_products_default_to_lot_expiry_tracking(self):
        category = self.env["product.category"].create(
            {"name": "Default Expiry Tracking Test"}
        )
        product = self.env["product.template"].create(
            {
                "name": "Default Tracked Medical Product",
                "categ_id": category.id,
                "expiration_time": 365,
            }
        )
        service = self.env["product.template"].create(
            {
                "name": "Non-stock Service Test",
                "categ_id": category.id,
                "is_storable": False,
            }
        )

        self.assertTrue(product.is_storable)
        self.assertEqual(product.tracking, "lot")
        self.assertTrue(product.use_expiration_date)
        self.assertTrue(product.fefo_ready)
        self.assertFalse(service.is_storable)
        self.assertEqual(service.tracking, "none")
        self.assertFalse(service.use_expiration_date)
        self.assertFalse(service.fefo_ready)

    def test_tracked_stock_product_requires_expiration_time(self):
        category = self.env["product.category"].create(
            {"name": "Required Expiration Time Test"}
        )

        with self.assertRaisesRegex(ValidationError, "Expiration Time"):
            self.env["product.template"].create(
                {
                    "name": "Medicine Without Shelf Life",
                    "categ_id": category.id,
                }
            )

    def test_receipt_creates_batch_with_all_fefo_dates(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": self.product.id,
                "product_uom_qty": 3.0,
                "product_uom": self.product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        picking.action_confirm()
        move.move_line_ids.unlink()

        today = fields.Date.context_today(self)
        expiry_date = today + timedelta(days=120)
        move_line = self.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "picking_id": picking.id,
                "product_id": self.product.id,
                "product_uom_id": self.product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
                "lot_name": "STAFF-VALUE-MUST-BE-REPLACED",
                "quantity": 3.0,
                "picked": True,
            }
        )
        move.picked = True
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()

        lot = move_line.lot_id
        self.assertTrue(lot)
        self.assertRegex(
            lot.name,
            r"^LOT/%s/%s/\d{5}$"
            % (self.product.default_code or self.product.id, today.strftime("%Y%m%d")),
        )
        self.assertNotEqual(lot.name, "STAFF-VALUE-MUST-BE-REPLACED")
        self.assertTrue(lot.medical_auto_generated)
        self.assertEqual(
            lot.supplier_batch_number, "STAFF-VALUE-MUST-BE-REPLACED"
        )
        self.assertEqual(lot.manufacturing_date, today)
        self.assertEqual(fields.Date.to_date(lot.expiration_date), expiry_date)
        self.assertEqual(move_line.lot_id, lot)

    def test_tracked_stock_product_rejects_zero_expiration_time(self):
        with self.assertRaisesRegex(ValidationError, "Expiration Time"):
            self.product.expiration_time = 0

    def test_receipt_blocks_migrated_product_without_shelf_life(self):
        category = self.env["product.category"].create(
            {"name": "Missing Shelf Life Migration Test"}
        )
        product_template = self.env["product.template"].create(
            {
                "name": "Migrated Medicine Without Shelf Life",
                "categ_id": category.id,
                "is_storable": False,
            }
        )
        product_template.with_context(
            medical_expiry_allow_missing_shelf_life=True
        ).write(
            {
                "is_storable": True,
                "tracking": "lot",
                "use_expiration_date": True,
            }
        )
        product = product_template.product_variant_id
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": product.id,
                "product_uom_qty": 1.0,
                "product_uom": product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )

        with self.assertRaisesRegex(UserError, "no Expiration Time configured"):
            picking.with_context(skip_backorder=True).button_validate()

    def test_draft_receipt_generates_lot_before_standard_sanity_check(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": self.product.id,
                "product_uom_qty": 2.0,
                "product_uom": self.product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        picking.with_context(skip_backorder=True).button_validate()

        self.assertEqual(picking.state, "done")
        self.assertTrue(move.move_line_ids.lot_id.medical_auto_generated)

    def test_automatic_lot_generation_is_idempotent(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": self.product.id,
                "product_uom_qty": 1.0,
                "product_uom": self.product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        picking.action_confirm()
        move.quantity = 1.0

        picking._create_automatic_receipt_lots()
        first_lot = move.move_line_ids.lot_id
        picking._create_automatic_receipt_lots()

        self.assertEqual(move.move_line_ids.lot_id, first_lot)
        self.assertEqual(
            self.env["stock.lot"].search_count(
                [
                    ("id", "=", first_lot.id),
                    ("medical_auto_generated", "=", True),
                ]
            ),
            1,
        )

    def test_automatic_lot_uses_warehouse_local_receipt_date(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": self.product.id,
                "product_uom_qty": 1.0,
                "product_uom": self.product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        picking.action_confirm()
        move.quantity = 1.0

        receipt_utc = datetime(2026, 7, 14, 22, 0, 0)
        with patch.object(fields.Datetime, "now", return_value=receipt_utc):
            picking.with_context(tz="Europe/Moscow")._create_automatic_receipt_lots()

        lot = move.move_line_ids.lot_id
        self.assertEqual(lot.manufacturing_date, date(2026, 7, 15))
        self.assertRegex(lot.name, r"^LOT/FEFO-TEST/20260715/\d{5}$")

    def test_non_expiring_serial_product_gets_one_lot_per_unit(self):
        non_medical_category = self.env["product.category"].create(
            {"name": "Non-medical Serial Test"}
        )
        product = self.env["product.product"].create(
            {
                "name": "Tracked Non-expiring Device",
                "default_code": "DEVICE/SERIAL",
                "is_storable": True,
                "tracking": "serial",
                "use_expiration_date": False,
                "categ_id": non_medical_category.id,
            }
        )
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.incoming_type.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move = self.env["stock.move"].create(
            {
                "picking_id": picking.id,
                "product_id": product.id,
                "product_uom_qty": 2.0,
                "product_uom": product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        picking.action_confirm()
        move.move_line_ids.unlink()
        self.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "picking_id": picking.id,
                "product_id": product.id,
                "product_uom_id": product.uom_id.id,
                "location_id": self.supplier_location.id,
                "location_dest_id": self.stock_location.id,
                "quantity": 2.0,
                "picked": True,
            }
        )
        move.picked = True

        picking.with_context(skip_backorder=True).button_validate()

        lines = move.move_line_ids
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines.mapped("quantity"), [1.0, 1.0])
        self.assertEqual(len(lines.lot_id), 2)
        self.assertTrue(all(lines.lot_id.mapped("medical_auto_generated")))
        self.assertFalse(any(lines.lot_id.mapped("expiration_date")))
        for lot in lines.lot_id:
            self.assertRegex(lot.name, r"^LOT/DEVICE-SERIAL/\d{8}/\d{5}$")
