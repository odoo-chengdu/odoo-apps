# -*- coding: utf-8 -*-
{
    "name": "Required Field Asterisk",
    "summary": "Show a red asterisk next to required field labels in form views",
    "version": "19.0.1.0.0",
    "license": "AGPL-3",
    "author": "openerp.hk",
    "website": "https://www.openerp.hk",
    "category": "Extra Tools",
    "depends": ["web"],
    "data": [],
    "assets": {
        "web.assets_backend": [
            "required_field/static/src/**/*",
        ]
    },
    "installable": True,
    "auto_install": False,
    "application": False,
    "images": [
        "static/description/img/screenshot-1.png",
        "static/description/img/screenshot-2.png",
    ],
}
