{
    "name": "Medical Landed Cost Automation",
    "summary": "Automatic shipment landed-cost allocation and product costing",
    "version": "19.0.1.0.0",
    "category": "Inventory/Inventory",
    "license": "LGPL-3",
    "author": "Medical Importer",
    "depends": [
        "stock_landed_costs",
        "medical_import_management",
        "medical_sales_control",
        "account",
        "mail",
    ],
    "data": [
        "data/landed_cost_products.xml",
        "views/medical_import_shipment_views.xml",
        "views/stock_landed_cost_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    "application": False,
}
