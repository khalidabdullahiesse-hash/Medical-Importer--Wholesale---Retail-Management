from odoo.exceptions import UserError

from . import models


def pre_init_hook(env):
    """Prevent installing both alternative receipt-control approaches."""
    conflicting = env["ir.module.module"].search(
        [
            ("name", "=", "medical_import_approval_gate"),
            ("state", "=", "installed"),
        ],
        limit=1,
    )
    if conflicting:
        raise UserError(
            "Medical Import Routing and Medical Import Approval Gate are "
            "alternative approaches and cannot be installed together."
        )


def post_init_hook(env):
    """Enable and label Odoo's native three-step receipt route per warehouse."""
    warehouses = env["stock.warehouse"].search([])
    warehouses.write({"reception_steps": "three_steps"})
    for warehouse in warehouses:
        warehouse.wh_qc_stock_loc_id.write(
            {
                "name": "Medical Operation",
                "is_medical_operation_location": True,
            }
        )
        warehouse.qc_type_id.name = "Medical Operation Transfer"
        warehouse.store_type_id.name = "Medical Operation Approval Transfer"
