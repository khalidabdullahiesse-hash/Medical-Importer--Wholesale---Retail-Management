from odoo.tests import tagged

from .common import MedicalTestCommon


@tagged("post_install", "-at_install", "medical_import_management")
class TestMedicalImport(MedicalTestCommon):
    def test_create_medical_import(self):
        """A newly recorded import must start in draft."""
        medical_import = self.env["medical.import"].create(
            {"name": "DRAFT-IMPORT", "supplier_id": self.supplier.id}
        )
        self.assertEqual(medical_import.state, "draft")

    def test_action_create_purchase_order(self):
        """Creating a PO must link it and advance the import to ordered."""
        self.medical_import.action_create_purchase_order()
        self.assertTrue(self.medical_import.purchase_order_id)
        self.assertEqual(self.medical_import.state, "ordered")
        self.assertEqual(
            self.medical_import.purchase_order_id.partner_id, self.supplier
        )

    def test_purchase_order_back_reference(self):
        """The generated purchase order must point back to its medical import."""
        self.medical_import.action_create_purchase_order()
        self.assertEqual(
            self.medical_import.purchase_order_id.medical_import_id,
            self.medical_import,
        )
