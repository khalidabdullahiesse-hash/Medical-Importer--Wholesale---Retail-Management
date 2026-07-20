from itertools import count

from odoo import Command, fields
from odoo.tests.common import TransactionCase


class MedicalTestCommon(TransactionCase):
    """Shared fixtures and stock helpers for the complete medical receipt flow."""

    _warehouse_counter = count(1)
    quantity = 10.0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        suffix = next(cls._warehouse_counter)
        cls.supplier = cls.env["res.partner"].create(
            {"name": f"Medical Test Supplier {suffix}", "supplier_rank": 1}
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": f"Tracked Test Medicine {suffix}",
                "is_storable": True,
                "tracking": "lot",
                "expiration_time": 365,
                "drug_schedule": "otc",
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].create(
            {"name": f"Medical Test Warehouse {suffix}", "code": f"M{suffix:02d}"}
        )
        cls.warehouse.reception_steps = "three_steps"
        cls.warehouse.wh_qc_stock_loc_id.write(
            {"name": "Medical Operation", "is_medical_operation_location": True}
        )
        cls.warehouse.qc_type_id.name = "Medical Operation Transfer"
        cls.warehouse.store_type_id.name = "Medical Operation to Stock"
        cls.medical_import = cls.env["medical.import"].create(
            {"name": f"TEST-IMPORT-{suffix}", "supplier_id": cls.supplier.id}
        )
        reviewer_group = cls.env.ref(
            "medical_import_routing.group_medical_compliance_reviewer"
        )
        cls.reviewer = cls.env["res.users"].create(
            {
                "name": f"Medical Reviewer {suffix}",
                "login": f"medical-reviewer-{suffix}",
                "group_ids": [Command.link(reviewer_group.id)],
            }
        )

    def _create_purchase_order(self, quantity=None, medical_import=None):
        """Return a confirmed PO tied to a fresh medical import and test warehouse."""
        quantity = quantity or self.quantity
        medical_import = medical_import or self.env["medical.import"].create(
            {
                "name": self.env["ir.sequence"].next_by_code("medical.import.test")
                or f"TEST-IMPORT-{fields.Datetime.now()}",
                "supplier_id": self.supplier.id,
            }
        )
        medical_import.action_create_purchase_order()
        order = medical_import.purchase_order_id
        order.picking_type_id = self.warehouse.in_type_id
        self.env["purchase.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.product.id,
                "name": self.product.display_name,
                "product_qty": quantity,
                "product_uom_id": self.product.uom_id.id,
                "price_unit": 10.0,
                "date_planned": fields.Datetime.now(),
            }
        )
        order.button_confirm()
        return order

    def _receipt(self, order):
        return order.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
        )[:1]

    def _new_lot(self, name):
        return self.env["stock.lot"].create(
            {
                "name": name,
                "product_id": self.product.id,
                "expiration_date": fields.Datetime.add(fields.Datetime.now(), months=12),
            }
        )

    def _set_done_lots(self, picking, lot_quantities):
        """Replace reservations with explicit done quantities for one or more lots."""
        picking.action_assign()
        move = picking.move_ids.filtered(lambda item: item.product_id == self.product)[:1]
        move.move_line_ids.unlink()
        for lot, quantity in lot_quantities:
            self.env["stock.move.line"].create(
                {
                    "move_id": move.id,
                    "picking_id": picking.id,
                    "product_id": self.product.id,
                    "product_uom_id": self.product.uom_id.id,
                    "location_id": picking.location_id.id,
                    "location_dest_id": picking.location_dest_id.id,
                    "lot_id": lot.id,
                    "quantity": quantity,
                }
            )

    def _validate_picking(self, picking):
        """Validate without interactive immediate/backorder wizard interruptions."""
        result = picking.with_context(
            skip_immediate=True,
            skip_backorder=True,
            medical_import_shipment_close=True,
            preserve_incoming_lot=True,
        ).button_validate()
        self.assertEqual(picking.state, "done", result)
        return result

    def _receive_to_medical_operation(self, order, lot_quantities=None):
        """Validate Supplier -> Input -> Medical Operation and return its review."""
        receipt = self._receipt(order)
        lot_quantities = lot_quantities or [
            (self._new_lot(f"LOT-{order.id}"), order.order_line.product_qty)
        ]
        self._set_done_lots(receipt, lot_quantities)
        self._validate_picking(receipt)
        medical_picking = receipt.move_ids.move_dest_ids.picking_id[:1]
        medical_picking.action_assign()
        self._validate_picking(medical_picking)
        return medical_picking.medical_operation_id

    def _quantity_at(self, location, lot=None):
        """Return physical on-hand quantity, including stock reserved downstream."""
        domain = [
            ("product_id", "=", self.product.id),
            ("location_id", "=", location.id),
        ]
        if lot:
            domain.append(("lot_id", "=", lot.id))
        return sum(
            self.env["stock.quant"].search(domain).mapped("quantity")
        )
