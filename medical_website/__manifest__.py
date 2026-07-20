{
    "name": "Meducial Website",
    "summary": "Professional public website for Meducial medical distribution",
    "version": "19.0.1.0.0",
    "category": "Website/Website",
    "license": "LGPL-3",
    "author": "Meducial",
    "depends": ["website", "medical_base"],
    "data": [
        "views/website_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "medical_website/static/src/scss/meducial.scss",
        ],
    },
    "installable": True,
    "application": True,
    "post_init_hook": "post_init_hook",
}

