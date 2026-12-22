# -*- coding: utf-8 -*-
{
    "name": "Access Control",
    "summary": "Graphical role-based menu, field, record and button permissions",
    "description": """
Graphical Access Control
========================

Configure menu, field, record and button permissions by role with a visual console.

English is the source UI language; Simplified Chinese (zh_CN) is included.
Excel import requires Python package xlrd.
Third-party: zTree (MIT) under static/src/ztree_lib/.
""",
    "author": "openerp.hk",
    "website": "https://cdn.openerp.hk/",
    "version": "19.0.1.0.0",
    "category": "Administration",
    "depends": ["base", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/openerphk_authority.xml",
        "views/authority_role_menu_client.xml",
        "views/res_users.xml",
        "wizard/import_authority_wizard.xml",
        "views/menu.xml",
    ],
    "images": [
        "static/description/icon.png",
        "static/description/img/screenshot-1.png",
        "static/description/img/screenshot-2.png",
    ],
    "application": True,
    "installable": True,
    "auto_install": False,
    "license": "LGPL-3",
    "price": 399.0,
    "currency": "USD",
    "external_dependencies": {
        "python": ["xlrd"],
    },
    "post_init_hook": "post_init_hook",
    "assets": {
        "web.assets_backend": [
            ("include", "web._assets_jquery"),
            "maidoo_access_control/static/src/**/*",
        ]
    },
}
