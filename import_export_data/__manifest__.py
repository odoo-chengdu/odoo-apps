# -*- coding: utf-8 -*-
{
    "name": "Import Export Templates",
    "summary": "Define Excel import/export templates and import records from list views",
    "description": "Excel import/export templates per model. Requires openpyxl.",
    "author": "openerp.hk",
    "website": "https://www.openerp.hk",
    "category": "Extra Tools",
    "version": "19.0.1.0.0",
    "license": "AGPL-3",
    "depends": ["web"],
    "external_dependencies": {
        "python": ["openpyxl"],
    },
    "data": [
        "security/ir.model.access.csv",
        "wizard/import_wizard.xml",
        "views/export_import_template.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "import_export_data/static/src/import_records/import_records.js",
            "import_export_data/static/src/import_records/import_records.xml",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
    "images": [
        "static/description/img/screenshot-1.png",
        "static/description/img/screenshot-2.png",
    ],
}
