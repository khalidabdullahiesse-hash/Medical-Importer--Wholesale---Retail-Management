from odoo.tests import tagged

from .common import MedicalTestCommon


@tagged("post_install", "-at_install", "medical_import_management")
class TestPurchaseIntegration(MedicalTestCommon):
    def test_po_confirmation_creates_pickings(self):
        """Native push rules must produce Receipt, Review, and Stock pickings in order."""
        order = self._create_purchase_order()
        receipt = self._receipt(order)
        self.assertEqual(receipt.location_dest_id, self.warehouse.wh_input_stock_loc_id)

        lot = self._new_lot("PICKING-SEQUENCE")
        self._set_done_lots(receipt, [(lot, self.quantity)])
        self._validate_picking(receipt)
        medical_picking = receipt.move_ids.move_dest_ids.picking_id[:1]
        self.assertEqual(medical_picking.location_id, self.warehouse.wh_input_stock_loc_id)
        self.assertEqual(
            medical_picking.location_dest_id, self.warehouse.wh_qc_stock_loc_id
        )

        medical_picking.action_assign()
        self._validate_picking(medical_picking)
        stock_picking = medical_picking._get_medical_stock_transfer()
        self.assertEqual(stock_picking.location_id, self.warehouse.wh_qc_stock_loc_id)
        self.assertEqual(stock_picking.location_dest_id, self.warehouse.lot_stock_id)
        self.assertEqual(len(receipt | medical_picking | stock_picking), 3)

    def test_lot_assignment_on_receipt(self):
        """Receipt validation must stamp the actual lot with import and pending status."""
        order = self._create_purchase_order()
        lot = self._new_lot("RECEIPT-LINKED-LOT")
        receipt = self._receipt(order)
        self._set_done_lots(receipt, [(lot, self.quantity)])
        self._validate_picking(receipt)
        self.assertEqual(lot.medical_import_id, order.medical_import_id)
        self.assertEqual(lot.compliance_status, "pending")

    def test_partial_receipt(self):
        """Only the received portion may enter review while PO quantity remains outstanding."""
        order = self._create_purchase_order(quantity=10.0)
        lot = self._new_lot("PARTIAL-LOT")
        receipt = self._receipt(order)
        self._set_done_lots(receipt, [(lot, 4.0)])
        self._validate_picking(receipt)
        medical_picking = receipt.move_ids.move_dest_ids.picking_id[:1]
        medical_picking.action_assign()
        self._validate_picking(medical_picking)
        operation = medical_picking.medical_operation_id
        self.assertTrue(operation)
        self.assertEqual(sum(operation.picking_id.move_ids.mapped("quantity")), 4.0)
        self.assertEqual(order.order_line.qty_received, 4.0)
        self.assertEqual(order.order_line.product_qty - order.order_line.qty_received, 6.0)

    def test_multiple_lots_use_one_operation_per_picking(self):
        """One review must aggregate every lot carried by its routed picking."""
        order = self._create_purchase_order()
        lots = self._new_lot("MULTI-A") | self._new_lot("MULTI-B")
        operation = self._receive_to_medical_operation(
            order, [(lots[0], 4.0), (lots[1], 6.0)]
        )
        self.assertEqual(len(operation), 1)
        self.assertEqual(operation.picking_id.move_line_ids.lot_id, lots)
