{
    "name": "Medical Import - Routed Medical Operations",
    "summary": "Route medical imports through shipment receipt and medical review",
    "version": "19.0.1.0.0",
    "category": "Inventory/Inventory",
    "license": "LGPL-3",
    "author": "Medical Importer",
    "depends": [
        "medical_import_management",
        "purchase_stock",
        "mail",
    ],
    "data": [
        "security/medical_operation_security.xml",
        "security/ir.model.access.csv",
        "data/medical_operation_sequence.xml",
        "views/medical_operation_views.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
