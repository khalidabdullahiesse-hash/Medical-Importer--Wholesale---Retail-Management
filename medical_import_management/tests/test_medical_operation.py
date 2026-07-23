from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import MedicalTestCommon


@tagged("post_install", "-at_install", "medical_import_management")
class TestMedicalOperation(MedicalTestCommon):
    def test_medical_operation_auto_created_on_shipment_validation(self):
        """Completing Input -> Medical Operation must create one pending review."""
        order = self._create_purchase_order()
        operation = self._receive_to_medical_operation(order)
        self.assertEqual(operation.state, "pending")
        self.assertEqual(operation.medical_import_id, order.medical_import_id)
        self.assertTrue(operation.picking_id.location_dest_id.is_medical_operation_location)

    def test_action_approve(self):
        """Reviewer approval must release the downstream transfer into Stock."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        stock_picking = operation.picking_id._get_medical_stock_transfer()
        operation.with_user(self.reviewer).action_approve()
        self.assertEqual(operation.state, "approved")
        self.assertEqual(stock_picking.state, "done")
        self.assertEqual(operation.reviewer_id, self.reviewer)
        self.assertEqual(
            set(operation.picking_id.move_line_ids.lot_id.mapped("compliance_status")),
            {"approved"},
        )
        self.assertEqual(
            set(operation.picking_id.move_line_ids.lot_id.mapped("quality_status")),
            {"released"},
        )

    def test_action_reject(self):
        """Rejection must retain stock in review and mark every lot rejected."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        stock_picking = operation.picking_id._get_medical_stock_transfer()
        operation.compliance_notes = "Batch documentation mismatch"
        operation.with_user(self.reviewer).action_reject()
        self.assertEqual(operation.state, "rejected")
        self.assertNotEqual(stock_picking.state, "done")
        self.assertEqual(
            set(operation.picking_id.move_line_ids.lot_id.mapped("compliance_status")),
            {"rejected"},
        )
        self.assertEqual(
            set(operation.picking_id.move_line_ids.lot_id.mapped("quality_status")),
            {"rejected"},
        )

    def test_rejection_requires_notes(self):
        """A reviewer must record the reason before rejecting a batch."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        with self.assertRaises(UserError):
            operation.with_user(self.reviewer).action_reject()

    def test_approve_twice_is_controlled(self):
        """Repeated approval must fail cleanly and never validate twice."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        operation.with_user(self.reviewer).action_approve()
        with self.assertRaises(UserError):
            operation.with_user(self.reviewer).action_approve()

    def test_non_reviewer_cannot_approve(self):
        """Ordinary inventory users must not be able to release reviewed medicine."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        user = self.env["res.users"].create(
            {
                "name": "Unauthorized Stock User",
                "login": "unauthorized-stock-user",
                "group_ids": [(6, 0, [self.env.ref("stock.group_stock_user").id])],
            }
        )
        with self.assertRaises(AccessError):
            operation.with_user(user).action_approve()
