# -*- coding: utf-8 -*-
{
    "name": "List Batch Modify",
    "summary": "Batch-edit multiple selected list records in one form dialog",
    "description": "Batch-edit selected list records in one form dialog. Technical name multi_write_v17. Targets Odoo 19.0.",
    "author": "openerp.hk",
    "website": "https://www.openerp.hk",
    "category": "Extra Tools",
    "version": "19.0.1.0.0",
    "license": "LGPL-3",
    "depends": ["web"],
    "data": [],
    "assets": {
        "web.assets_backend": [
            "multi_write_v17/static/src/js/multi_write_v17.js",
        ]
    },
    "installable": True,
    "application": False,
    "images": [
        "static/description/img/screenshot-1.png",
        "static/description/img/screenshot-2.png",
    ],
}
