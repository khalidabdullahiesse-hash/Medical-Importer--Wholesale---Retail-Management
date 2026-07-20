{
    "name": "Medical Import - Approval Gate",
    "summary": "Require paid medical imports to pass approval before receipt validation",
    "version": "19.0.1.0.0",
    "category": "Inventory/Inventory",
    "license": "LGPL-3",
    "author": "Medical Importer",
    "depends": [
        "medical_import_management",
        "purchase_stock",
        "account",
        "mail",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/medical_operation_sequence.xml",
        "views/medical_operation_views.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "installable": True,
    "application": False,
}
