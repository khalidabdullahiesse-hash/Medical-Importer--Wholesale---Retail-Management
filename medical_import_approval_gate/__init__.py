from odoo.exceptions import UserError

from . import models


def pre_init_hook(env):
    """Prevent installing both alternative receipt-control approaches."""
    conflicting = env["ir.module.module"].search(
        [
            ("name", "=", "medical_import_routing"),
            ("state", "=", "installed"),
        ],
        limit=1,
    )
    if conflicting:
        raise UserError(
            "Medical Import Approval Gate and Medical Import Routing are "
            "alternative approaches and cannot be installed together."
        )
