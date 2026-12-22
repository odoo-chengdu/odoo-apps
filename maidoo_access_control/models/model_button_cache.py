# -*- coding: utf-8 -*-

import json

from odoo import api, fields, models


class OpenerphkModelButtonCache(models.Model):
    """按模型预生成按钮权限目录；仅在视图/绑定动作变更时写入，打开子菜单时只读。"""

    _name = 'openerphk.model.button.cache'
    _description = 'Model view button registry for authority panel'

    model_name = fields.Char(required=True, index=True)
    button_data = fields.Text()

    _model_name_uniq = models.Constraint(
        'UNIQUE(model_name)',
        'Model button registry must be unique per model.',
    )

    @api.model
    def get_buttons(self, model_name):
        """只读已生成的权限目录，不在此处触发解析或刷新。"""
        if not model_name:
            return []
        cache = self.sudo().search([('model_name', '=', model_name)], limit=1)
        if not cache:
            return []
        try:
            return json.loads(cache.button_data or '[]')
        except (TypeError, ValueError):
            return []

    @api.model
    def sync_model(self, model_name):
        """根据模型下全部视图与绑定动作重建按钮权限目录。"""
        if not model_name:
            return []
        authority = self.env['openerphk.authority']
        old_keys = set()
        cache = self.sudo().search([('model_name', '=', model_name)], limit=1)
        if cache:
            try:
                old_keys = {
                    b.get('permission_key')
                    for b in json.loads(cache.button_data or '[]')
                    if b.get('permission_key')
                }
            except (TypeError, ValueError):
                old_keys = set()

        buttons = authority._collect_buttons_for_model(model_name)
        data = json.dumps(buttons, ensure_ascii=False)
        if cache:
            cache.write({'button_data': data})
        else:
            self.sudo().create({'model_name': model_name, 'button_data': data})

        new_keys = {b.get('permission_key') for b in buttons if b.get('permission_key')}
        authority._sync_model_menu_authority_button_keys(model_name, old_keys, new_keys)
        return buttons

    @api.model
    def sync_models(self, model_names):
        for model_name in {m for m in (model_names or []) if m}:
            self.sync_model(model_name)

    @api.model
    def sync_all_models(self):
        """扫描全部已有视图所属模型，生成/更新按钮权限目录。"""
        views = self.env['ir.ui.view'].sudo().search([
            ('type', 'in', ('list', 'form', 'kanban')),
            ('model', '!=', False),
        ])
        models = sorted(set(views.mapped('model')))
        self.sync_models(models)
        button_count = sum(len(self.get_buttons(m)) for m in models)
        return {
            'model_count': len(models),
            'button_count': button_count,
        }
