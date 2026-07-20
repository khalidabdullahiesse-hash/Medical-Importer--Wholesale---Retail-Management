from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import MedicalTestCommon


@tagged("post_install", "-at_install", "medical_import_management")
class TestStockGating(MedicalTestCommon):
    def test_cannot_validate_stock_transfer_without_approval(self):
        """The final internal transfer is forbidden while review is pending."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        with self.assertRaises(UserError):
            operation.picking_id._get_medical_stock_transfer().button_validate()

    def test_stock_not_available_before_approval(self):
        """Reviewed goods must reside only in Medical Operation before approval."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        self.assertEqual(self._quantity_at(self.warehouse.lot_stock_id), 0.0)
        self.assertEqual(
            self._quantity_at(self.warehouse.wh_qc_stock_loc_id), self.quantity
        )
        self.assertEqual(operation.state, "pending")

    def test_stock_available_after_approval(self):
        """Approval must make the complete received quantity available in Stock."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        operation.with_user(self.reviewer).action_approve()
        self.assertEqual(
            self._quantity_at(self.warehouse.lot_stock_id), self.quantity
        )
        self.assertEqual(self._quantity_at(self.warehouse.wh_qc_stock_loc_id), 0.0)

    def test_rejected_stock_never_reaches_inventory(self):
        """Rejected medicine must remain quarantined outside usable inventory."""
        operation = self._receive_to_medical_operation(self._create_purchase_order())
        operation.compliance_notes = "Rejected by compliance"
        operation.with_user(self.reviewer).action_reject()
        self.assertEqual(self._quantity_at(self.warehouse.lot_stock_id), 0.0)
        self.assertEqual(
            self._quantity_at(self.warehouse.wh_qc_stock_loc_id), self.quantity
        )
        with self.assertRaises(UserError):
            operation.picking_id._get_medical_stock_transfer().button_validate()
