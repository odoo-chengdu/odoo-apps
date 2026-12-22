# -*- coding: utf-8 -*-

from odoo import fields, models


class OpenerphkAppPage(models.Model):
    """可配置的 App 页面名称，供角色在「角色菜单权限」中勾选授权。"""

    _name = 'openerphk.app.page'
    _description = 'App page (name) for role permission'
    _order = 'sequence, id'

    name = fields.Char(string='Page name', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    note = fields.Char(string='Internal note')
