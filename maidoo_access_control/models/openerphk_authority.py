# -*- coding: utf-8 -*-

import json

from lxml import etree

from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools.safe_eval import safe_eval


def _normalize_btn_text(text):
    return " ".join((text or "").split()).strip()


def _parse_openerphk_button_keys(keys_text):
    """解析按钮白名单。None/空串表示未配置；'[]' 表示已配置但全部禁止。"""
    if keys_text is None:
        return None
    text = str(keys_text).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, list) else None


def _openerphk_button_keys_configured(keys_text):
    return _parse_openerphk_button_keys(keys_text) is not None


def _to_int_menu_id(v):
    try:
        return int(v)
    except Exception:
        return v


def _build_menu_parent_map(menus):
    """Odoo 19 load_menus 不再返回 parent_id，从 children 反推 {child_id: parent_id|False}。"""
    parent_of = {}
    for key, info in (menus or {}).items():
        mid = info.get('id')
        children = info.get('children') or []
        if mid in (False, None) or info.get('name') == 'root' or key == 'root':
            for cid in children:
                parent_of[_to_int_menu_id(cid)] = False
            continue
        pid = _to_int_menu_id(mid)
        for cid in children:
            parent_of[_to_int_menu_id(cid)] = pid
    return parent_of


def _menu_pid_for_ztree(parent_of, menu_id):
    pid = parent_of.get(_to_int_menu_id(menu_id), False)
    return pid if pid else 'root'


def _extract_button_label(btn):
    """提取按钮展示名称：string > o_stat_text > 可见文本。"""
    string = _normalize_btn_text(btn.get('string'))
    if string:
        return string

    stat_texts = [_normalize_btn_text(t) for t in btn.xpath(
        ".//*[contains(concat(' ', normalize-space(@class), ' '), ' o_stat_text ')]//text()"
    )]
    stat_texts = [t for t in stat_texts if t]
    if stat_texts:
        return stat_texts[-1]

    texts = [_normalize_btn_text(t) for t in btn.xpath(".//text()[normalize-space()]")]
    texts = [t for t in texts if t]
    if texts:
        return texts[-1]
    return ""


def _openerphk_field_in_embedded_view(node, root):
    """跳过 x2many 内嵌 list/form/kanban 中的字段（属于其他模型）。"""
    for ancestor in node.iterancestors():
        if ancestor is root:
            break
        if ancestor.tag in ('list', 'form', 'kanban'):
            parent = ancestor.getparent()
            if parent is not None and parent.tag == 'field':
                return True
    return False


def _empty_field_perm_cfg():
    return {'enabled': True, 'edit': False, 'hide': False, 'required': False}


def _normalize_field_perm_cfg(value):
    """规范为 {enabled, edit, hide, required}；未启用返回 None。

    兼容旧版字符串：edit/read/hide/required。
    隐藏与必填互斥：同时为真时保留隐藏。
    """
    if value is None or value is False:
        return None
    if isinstance(value, str):
        mode = value.strip().lower()
        legacy = {
            'edit': {'enabled': True, 'edit': True, 'hide': False, 'required': False},
            'read': {'enabled': True, 'edit': False, 'hide': False, 'required': False},
            'hide': {'enabled': True, 'edit': False, 'hide': True, 'required': False},
            'required': {'enabled': True, 'edit': True, 'hide': False, 'required': True},
        }
        return legacy.get(mode)
    if not isinstance(value, dict):
        return None
    enabled = bool(value.get('enabled', True))
    if not enabled:
        return None
    edit = bool(value.get('edit'))
    hide = bool(value.get('hide'))
    required = bool(value.get('required'))
    if hide and required:
        required = False
    return {
        'enabled': True,
        'edit': edit,
        'hide': hide,
        'required': required,
    }


def _parse_openerphk_field_perms(keys_text):
    """解析字段权限。返回 {field: {enabled, edit, hide, required}}；未配置返回 None。"""
    if keys_text is None:
        return None
    text = str(keys_text).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if isinstance(data, list):
        if not data:
            return None
        result = {}
        for name in data:
            if not name:
                continue
            cfg = _normalize_field_perm_cfg('edit')
            if cfg:
                result[str(name)] = cfg
        return result or None
    if isinstance(data, dict):
        result = {}
        for name, value in data.items():
            if not name:
                continue
            cfg = _normalize_field_perm_cfg(value)
            if cfg:
                result[str(name)] = cfg
        return result or None
    return None


def _merge_field_perm_cfg(current, incoming):
    """多角色合并：取更宽松（可编辑/必填优先于隐藏）。"""
    if not incoming:
        return current
    if not current:
        return dict(incoming)
    edit = bool(current.get('edit') or incoming.get('edit'))
    required = bool(current.get('required') or incoming.get('required'))
    hide = bool(current.get('hide') or incoming.get('hide'))
    if edit or required:
        hide = False
    if hide:
        required = False
    return {
        'enabled': True,
        'edit': edit,
        'hide': hide,
        'required': required,
    }


class OpenerpHkAuthority(models.Model):
    _name = 'openerphk.authority'
    _description = 'Permission configuration'
    _parent_name = 'parent_id'
    _parent_store = True
    # _sql_constraints = [
    #     ('name', 'unique (name)', """角色名称在系统内唯一!"""),
    # ]

    name = fields.Char(string="Role Name")
    menu_ids = fields.Many2many('ir.ui.menu', string='Role menu configuration')
    app_menu_ids = fields.Many2many('app.menu', string='App permission menu configuration')
    user_ids = fields.Many2many(
        'res.users',
        string='Effective user',
        relation='res_user_openerphk_authority_rel',
        column1='authority_id',
        column2='user_id',
        domain=[('login', '!=', 'admin'), ('share', '=', False)],
    )
    sub_authority_ids = fields.One2many('sub.menu.authority', 'authority_id', string='Sub permission group')
    app_authority_ids = fields.One2many('app.menu.authority', 'authority_id', string='App sub permission group')
    parent_id = fields.Many2one('openerphk.authority', string='Parent Authority')
    child_ids = fields.One2many('openerphk.authority', 'parent_id', string='Child Authorities')
    parent_path = fields.Char(index=True)
    # product_category_ids = fields.Many2many('lm.product.category', string='产品分类')
    # store_ids = fields.Many2many('lm.store.management', string='门店')
    # status = fields.Boolean(string='启用',default=True)
    # role_desc = fields.Char(string='角色描述')
    # region_id = fields.Many2one('lm.region.management', string='区域', ondelete='restrict', index=True)

    def unlink(self):
        # 删除角色前先解除用户/菜单等多对多关系，避免中间表外键阻断删除。
        for rec in self:
            rec.write({
                'user_ids': [(5, 0, 0)],
                'menu_ids': [(5, 0, 0)],
                'app_menu_ids': [(5, 0, 0)],
            })
        return super().unlink()

    @api.model
    def _users_forbidden_for_roles(self):
        """admin（含 base.user_admin）不可加入任何角色。"""
        Users = self.env['res.users'].sudo().with_context(active_test=False)
        forbidden = Users.search([('login', '=', 'admin')])
        admin = self.env.ref('base.user_admin', raise_if_not_found=False)
        if admin:
            forbidden |= admin
        return forbidden


    def _command_linked_ids(self, commands):
        """Collect record ids that a many2many command list would link."""
        ids = set()
        if not commands:
            return ids
        if isinstance(commands, int):
            ids.add(commands)
            return ids
        for cmd in commands:
            if isinstance(cmd, int):
                ids.add(cmd)
                continue
            if not isinstance(cmd, (list, tuple)) or not cmd:
                continue
            op = cmd[0]
            if op == 4 and len(cmd) > 1 and cmd[1]:
                ids.add(cmd[1])
            elif op == 6 and len(cmd) > 2:
                ids.update(cmd[2] or [])
        return ids

    def _raise_if_admin_assigned_to_role(self, user_ids):
        forbidden = set(self._users_forbidden_for_roles().ids)
        if forbidden and (set(user_ids) & forbidden):
            raise UserError(_('Administrator (admin) cannot be assigned to any role.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('user_ids'):
                self._raise_if_admin_assigned_to_role(self._command_linked_ids(vals.get('user_ids')))
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('user_ids'):
            self._raise_if_admin_assigned_to_role(self._command_linked_ids(vals.get('user_ids')))
        return super().write(vals)

    @api.constrains('user_ids')
    def _check_user_ids_no_admin(self):
        forbidden = self._users_forbidden_for_roles()
        if not forbidden:
            return
        for rec in self:
            if rec.user_ids & forbidden:
                raise UserError(_('Administrator (admin) cannot be assigned to any role.'))

    @api.model
    def create_role_for_menu_panel(self, name, parent_id=False):
        """供「角色菜单权限」Client Action 侧栏快速新建角色。"""
        name = (name or '').strip()
        if not name:
            raise UserError(_('Please enter a role name.'))
        vals = {'name': name}
        if parent_id:
            parent_id = int(parent_id)
            parent = self.browse(parent_id)
            if not parent.exists():
                raise UserError(_('Parent role does not exist.'))
            vals['parent_id'] = parent_id
        role = self.create(vals)
        return {
            'id': role.id,
            'name': role.name,
            'parent_id': role.parent_id.id if role.parent_id else False,
        }

    @api.model
    def update_role_for_menu_panel(self, role_id, name, parent_id=False):
        """供 Client Action 右侧属性区保存角色属性。"""
        role = self.browse(int(role_id))
        if not role.exists():
            raise UserError(_('Role does not exist.'))
        name = (name or '').strip()
        if not name:
            raise UserError(_('Please enter a role name.'))
        vals = {'name': name}
        if parent_id:
            parent = self.browse(int(parent_id))
            if not parent.exists():
                raise UserError(_('Parent role does not exist.'))
            if parent.id == role.id:
                raise UserError(_('Parent role cannot be itself.'))
            cursor = parent
            while cursor:
                if cursor.id == role.id:
                    raise UserError(_('Parent role cannot be a child of the current role.'))
                cursor = cursor.parent_id
            vals['parent_id'] = parent.id
        else:
            vals['parent_id'] = False
        role.write(vals)
        return {
            'id': role.id,
            'name': role.name,
            'parent_id': role.parent_id.id if role.parent_id else False,
        }

    def action_create_record(self):
        view = self.env.ref('maidoo_access_control.openerphk_authority_view_form')
        return {
            'type': 'ir.actions.act_window',
            'name': 'New Role',
            'res_model': 'openerphk.authority',
            'view_mode': 'form',
            'views': [[view.id, 'form']],
            'target': 'new',
        }
    def action_edit_record(self):
        self.ensure_one()
        view = self.env.ref('maidoo_access_control.openerphk_authority_view_form')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Edit Access Configuration',
            'res_id': self.id,
            'res_model': 'openerphk.authority',
            'view_mode': 'form',
            'views': [[view.id, 'form']],
            'target': 'new',
        }

    @api.model
    def sync_all_model_button_registry(self):
        """一键扫描全部模型的视图与绑定动作，生成/更新按钮权限目录（已安装模块补录用）。"""
        return self.env['openerphk.model.button.cache'].sync_all_models()

    @api.model
    def action_sync_all_model_button_registry(self):
        """表单按钮：同步完成后弹出通知。"""
        stats = self.sync_all_model_button_registry()
        message = _(
            _('Built/updated button catalogs for %(model_count)s models (%(button_count)s button items).')
        ) % {
            'model_count': stats.get('model_count', 0),
            'button_count': stats.get('button_count', 0),
        }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Sync complete'),
                'message': message,
                'type': 'success',
                'sticky': False,
            },
        }

    #
    # def action_delete_record(self):
    #     self.ensure_one()
    #     self.unlink()
    #
    # def action_activate(self):
    #     self.ensure_one()
    #     self.write({'status': True})
    #
    # def action_deactivate(self):
    #     self.ensure_one()
    #     self.write({'status': False})

    def download_template(self):
        self.ensure_one()
        if self._context.get('import_type', '') == 'user':
            url = '/maidoo_access_control/static/template/import_users_template.xls'
        else:
            url = '/maidoo_access_control/static/template/import_groups_template.xls'

        return {
            'type': 'ir.actions.act_url',
            'target': 'new',
            'url': url
        }

    def import_user_data(self):
        """
        导入数据
        """
        self.ensure_one()
        view = self.env.ref('maidoo_access_control.import_authority_wizard_form')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Import',
            'res_model': 'import.authority.wizard',
            'view_mode': 'form',
            'views': [[view.id, 'form']],
            'target': 'new',
            'context': {
                'default_authority_id': self.id,
                'import_type': 'user'
            }
        }

    def import_group_data(self):
        """
        导入数据
        """
        self.ensure_one()
        view = self.env.ref('maidoo_access_control.import_authority_wizard_form')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Import',
            'res_model': 'import.authority.wizard',
            'view_mode': 'form',
            'views': [[view.id, 'form']],
            'target': 'new',
            'context': {
                'default_authority_id': self.id,
                'import_type': 'group'
            }
        }

    def get_menu_tree(self, with_user=False):
        """
        获取zTree数据格式的菜单树
        参数 orm的resId 不然无法获取已有权限菜单项
        :return: {
            'all_menu': all_menu,
            'authority_menu': authority_menu,
            'all_app_menu': all_app_menu,
            'authority_app_menu': authority_app_menu,
        }
        """
        menus = self.env['ir.ui.menu'].load_menus(bool(self.env.context.get('debug')))
        parent_of = _build_menu_parent_map(menus)
        all_menu = []
        all_app_menu = [{
                        "id": "app_root",
                        "name": "APP all menu",
                        "isParent": True,
                        "pId": 0,
                        "open": True
                    }]
        authority_menu = []
        authority_app_menu = [{
                        "id": "app_root",
                        "name": "APP permission menu",
                        "isParent": True,
                        "pId": 0,
                        "open": True
                    }]
        res = {
            'all_menu': all_menu,
            'authority_menu': authority_menu,
            'all_app_menu': all_app_menu,
            'authority_app_menu': authority_app_menu,
        }
        if not with_user:
            for i in menus:
                if menus[i]['name'] == 'root':
                    all_menu.append({
                        "id": "root",
                        "name": "All menus",
                        "pId": 0,
                        "open": True
                    })
                    authority_menu.append({
                        "id": "root",
                        "name": "Permission menu",
                        "pId": 0,
                        "open": True
                    })
                elif menus[i]['name'] != 'root':
                    all_menu.append({
                        "id": menus[i]['id'],
                        "name": menus[i]['name'],
                        "pId": _menu_pid_for_ztree(parent_of, menus[i]['id']),
                    })
                    if bool(menus[i]['children']) or menus[i]['id'] in self.menu_ids.ids:
                        authority_menu.append({
                            "id": menus[i]['id'],
                            "name": menus[i]['name'],
                            "pId": _menu_pid_for_ztree(parent_of, menus[i]['id']),
                            "isParent": True if bool(menus[i]['children']) else False,
                            'xmlid': menus[i]['xmlid']
                        })
            # app
            for i in self.env['app.menu'].search([]):
                all_app_menu.append({
                    "id": i.id,
                    "name": i.name,
                    "pId": i.parent_id.id if i.parent_id.id else 'app_root',
                    "isParent": True if i.child_ids else False
                })
                if i.child_ids or i.id in self.app_menu_ids.ids:
                    authority_app_menu.append({
                        "id": i.id,
                        "name": i.name,
                        "pId": i.parent_id.id if i.parent_id.id else 'app_root',
                        "isParent": True if i.child_ids else False
                    })

        else:
            records = self.sudo().search([])
            menu_mix = []
            app_mix = []
            for record in records:
                if self.env.uid in record.user_ids.ids:
                    if record.menu_ids.ids:
                        menu_mix += record.menu_ids.ids
                    for app_menu in  record.app_menu_ids:
                        app_authoritys = record.app_authority_ids.search([('menu_id', '=', app_menu.id)])
                        app_mix.append({
                            "name": app_menu.name,
                            "write": bool(app_authoritys.filtered(lambda authority: authority.openerphk_write)),
                            "create": bool(app_authoritys.filtered(lambda authority: authority.openerphk_create)),
                            "delete": bool(app_authoritys.filtered(lambda authority: authority.openerphk_delete)),
                            "export": bool(app_authoritys.filtered(lambda authority: authority.openerphk_export)),
                        })

            # 兼容策略：若只勾选了上级菜单，则默认放开其全部下级菜单
            # 避免“只勾一级，用户却看不到菜单”。
            menu_mix_set = set(_to_int_menu_id(mid) for mid in menu_mix)
            menu_by_id = {}
            for k in menus:
                menu_info = menus[k]
                menu_by_id[_to_int_menu_id(menu_info['id'])] = menu_info

            def _add_descendants(mid):
                m = menu_by_id.get(mid)
                if not m:
                    return
                for cid in (m.get('children') or []):
                    cid_i = _to_int_menu_id(cid)
                    if cid_i not in menu_mix_set:
                        menu_mix_set.add(cid_i)
                        _add_descendants(cid_i)

            for mid in list(menu_mix_set):
                _add_descendants(mid)
            menu_mix = list(menu_mix_set)

            if not menu_mix: # 代表没有配置任何菜单权限   默认不受权限控制
                res = {
                    'all_menu': [],
                    'authority_menu': []
                }
            for i in menus:
                menu_id = _to_int_menu_id(menus[i]['id'])
                if menus[i]['name'] != 'root' and menu_id not in menu_mix and not menus[i]['children']:
                    authority_menu.append({
                        "id": menu_id,
                        "name": menus[i]['name'],
                        "pId": _menu_pid_for_ztree(parent_of, menu_id),
                        'children': [],
                        "isParent": False,
                        'xmlid': menus[i]['xmlid']
                    })
                if menus[i]['name'] != 'root':
                    all_menu.append({
                        "id": menu_id,
                        "name": menus[i]['name'],
                        "pId": _menu_pid_for_ztree(parent_of, menu_id),
                        'children': [_to_int_menu_id(c) for c in (menus[i]['children'] or [])]
                    })
            res.update({
                'app_mix': app_mix
            })
        return res

    def get_click_menu_authority(self, menu_id):
        """
        获取点击菜单权限
        参数resId, menuId
        :return:{
            'openerphk_write': authority.openerphk_write,
            'openerphk_create': authority.openerphk_create,
            'openerphk_delete': authority.openerphk_delete,
            'openerphk_export': authority.openerphk_export,
        }
        """
        authority = self._get_or_create_model_authority_by_menu(menu_id)
        parsed_keys = _parse_openerphk_button_keys(authority.openerphk_button_keys)
        res = {
            'openerphk_write': authority.openerphk_write,
            'openerphk_create': authority.openerphk_create,
            'openerphk_delete': authority.openerphk_delete,
            'openerphk_export': authority.openerphk_export,
            'button_keys_configured': parsed_keys is not None,
            'openerphk_button_keys': parsed_keys if parsed_keys is not None else [],
        }
        return res

    def _openerphk_invalidate_view_templates_cache(self):
        """Invalidate compiled view/templates cache after permission changes."""
        registry = self.env.registry
        if hasattr(registry, 'clear_cache'):
            registry.clear_cache('templates')
            return
        invalidate = getattr(self.env, 'invalidate_ormcache', None)
        if callable(invalidate):
            invalidate('templates')
            return
        clear_all = getattr(registry, 'clear_all_caches', None)
        if callable(clear_all):
            clear_all()


    def get_user_model_button_permission(self, uid, model_name):
        """返回用户在指定模型上的按钮权限白名单配置。"""
        roles = self.search([('user_ids', 'in', [uid])])
        restricted = False
        allowed = set()
        for role in roles:
            model_auth = self.env['model.menu.authority'].search([
                ('authority_id', '=', role.id),
                ('model_name', '=', model_name),
            ], limit=1)
            if model_auth:
                parsed = _parse_openerphk_button_keys(model_auth.openerphk_button_keys)
                if parsed is not None:
                    restricted = True
                    allowed.update(parsed)
        return {
            'restricted': restricted,
            'allowed_keys': list(allowed),
        }

    @api.model
    def get_toolbar_binding_filter(self, model_name):
        """供 Web 端在 loadViews 后过滤操作/打印菜单，与 ir.actions.actions.get_bindings 白名单语义一致。"""
        if not model_name:
            return {'restricted': False}
        uid = self.env.uid
        if not self.get_user_model_button_permission(uid, model_name).get('restricted'):
            return {'restricted': False}
        aw = self.get_allowed_act_window_ids(uid, model_name)
        srv = self.get_allowed_server_action_ids(uid, model_name)
        rep = self.get_allowed_report_action_ids(uid, model_name)
        if aw is None and srv is None and rep is None:
            return {'restricted': False}

        def _pack(id_set):
            return list(id_set) if id_set is not None else None

        return {
            'restricted': True,
            'act_window_ids': _pack(aw),
            'server_ids': _pack(srv),
            'report_ids': _pack(rep),
        }

    @api.model
    def get_action_menu_static_permission(self, model_name):
        """控制「操作」菜单内建项（导出/复制/删除/归档），与 model.menu.authority 布尔字段一致。"""
        if not model_name:
            return {'apply': False}
        roles = self.search([('user_ids', 'in', [self.env.uid])])
        if not roles:
            return {'apply': False}
        export = delete = duplicate = archive = False
        found = False
        for role in roles:
            ma = self.env['model.menu.authority'].search([
                ('authority_id', '=', role.id),
                ('model_name', '=', model_name),
            ], limit=1)
            if ma:
                found = True
                export = export or bool(ma.openerphk_export)
                delete = delete or bool(ma.openerphk_delete)
                duplicate = duplicate or bool(ma.openerphk_create)
                archive = archive or bool(ma.openerphk_write)
        if not found:
            return {'apply': False}
        return {
            'apply': True,
            'export': export,
            'delete': delete,
            'duplicate': duplicate,
            'archive': archive,
        }

    @api.model
    def _get_allowed_binding_ids(self, uid, model_name, action_model):
        """按模型和动作模型名返回允许的 binding action id 集合。"""
        perm = self.get_user_model_button_permission(uid, model_name)
        if not perm.get('restricted'):
            return None
        prefix = f"binding:{action_model}:"
        keys = [k for k in (perm.get('allowed_keys') or []) if isinstance(k, str) and k.startswith(prefix)]
        # 若该动作类型未配置任何 binding key，则不对该类型做过滤（保持原生）
        if not keys:
            return None
        ids = set()
        for key in keys:
            raw = key[len(prefix):]
            try:
                ids.add(int(raw))
            except Exception:
                continue
        return ids

    @api.model
    def get_allowed_act_window_ids(self, uid, model_name):
        return self._get_allowed_binding_ids(uid, model_name, 'ir.actions.act_window')

    @api.model
    def get_allowed_server_action_ids(self, uid, model_name):
        return self._get_allowed_binding_ids(uid, model_name, 'ir.actions.server')

    @api.model
    def get_allowed_report_action_ids(self, uid, model_name):
        return self._get_allowed_binding_ids(uid, model_name, 'ir.actions.report')

    def _get_menu_res_model(self, menu_id):
        menu = self.env['ir.ui.menu'].browse(int(menu_id))
        if not menu.exists() or not menu.action:
            return False
        action = menu.action.sudo()
        if action._name != 'ir.actions.act_window':
            return False
        return action.res_model or False

    def _get_or_create_model_authority_by_menu(self, menu_id):
        model_name = self._get_menu_res_model(menu_id)
        if not model_name:
            # 无模型动作时兜底旧菜单粒度
            old = self.env['sub.menu.authority'].search([
                ('authority_id', '=', self.id), ('menu_id', '=', menu_id)
            ], limit=1)
            if old:
                return old
            return self.env['sub.menu.authority'].create({
                'authority_id': self.id,
                'menu_id': menu_id,
            })
        authority = self.env['model.menu.authority'].search([
            ('authority_id', '=', self.id),
            ('model_name', '=', model_name),
        ], limit=1)
        if authority:
            return authority
        # 首次迁移：若旧数据存在则带入
        old = self.env['sub.menu.authority'].search([
            ('authority_id', '=', self.id), ('menu_id', '=', menu_id)
        ], limit=1)
        vals = {
            'authority_id': self.id,
            'model_name': model_name,
        }
        if old:
            vals.update({
                'openerphk_write': old.openerphk_write,
                'openerphk_create': old.openerphk_create,
                'openerphk_delete': old.openerphk_delete,
                'openerphk_export': old.openerphk_export,
                'openerphk_button_keys': old.openerphk_button_keys,
            })
        return self.env['model.menu.authority'].create(vals)

    @api.model
    def _collect_buttons_from_view(self, view):
        """从单个视图 arch 解析按钮（视图创建/修改时由 sync_model 汇总到模型目录）。"""
        if not view.model or view.type not in ('list', 'form', 'kanban') or not view.arch_db:
            return []
        try:
            root = etree.fromstring(view.arch_db.encode('utf-8'))
        except Exception:
            return []
        buttons = []
        for btn in root.xpath(".//button"):
            name = (btn.get('name') or '').strip()
            label = _extract_button_label(btn) or name
            btn_type = (btn.get('type') or '').strip() or 'object'
            if not name and not label:
                continue
            key_part = name or label
            permission_key = f"{btn_type}:{key_part}"
            buttons.append({
                'key': permission_key,
                'permission_key': permission_key,
                'view_types': [view.type],
                'view_type': view.type,
                'label': label,
                'name': name,
                'type': btn_type,
            })
        return buttons

    @api.model
    def _sync_model_menu_authority_button_keys(self, model_name, old_registry_keys, new_registry_keys):
        """视图变更同步目录后，修正已配置过按钮白名单的角色记录。"""
        old_registry_keys = set(old_registry_keys or [])
        new_registry_keys = set(new_registry_keys or [])
        added = new_registry_keys - old_registry_keys
        removed = old_registry_keys - new_registry_keys
        if not added and not removed:
            return
        for auth in self.env['model.menu.authority'].search([('model_name', '=', model_name)]):
            parsed = _parse_openerphk_button_keys(auth.openerphk_button_keys)
            if parsed is None:
                continue
            keys = set(parsed)
            keys -= removed
            keys |= added
            auth.write({'openerphk_button_keys': json.dumps([str(k) for k in keys if k])})

    @api.model
    def _merge_view_buttons_into_map(self, button_map, view_buttons):
        for btn in view_buttons:
            permission_key = btn['permission_key']
            if permission_key not in button_map:
                button_map[permission_key] = {
                    'key': permission_key,
                    'permission_key': permission_key,
                    'view_types': list(btn.get('view_types') or []),
                    'view_type': btn.get('view_type') or '',
                    'label': btn.get('label') or '',
                    'name': btn.get('name') or '',
                    'type': btn.get('type') or 'object',
                }
                continue
            entry = button_map[permission_key]
            for vt in btn.get('view_types') or []:
                if vt not in entry['view_types']:
                    entry['view_types'].append(vt)
            if len(btn.get('label') or '') > len(entry['label']):
                entry['label'] = btn['label']

    @api.model
    def _collect_buttons_for_model(self, model_name):
        """视图/绑定动作变更时：汇总模型下各视图按钮并生成权限目录。"""
        if not model_name or model_name not in self.env:
            return []

        views = self.env['ir.ui.view'].sudo().search(
            [('model', '=', model_name), ('type', 'in', ('list', 'form', 'kanban'))],
            order='priority,id',
        )

        button_map = {}
        for view in views:
            self._merge_view_buttons_into_map(button_map, self._collect_buttons_from_view(view))

        for item in button_map.values():
            item['view_types'].sort()
            item['view_type'] = ",".join(item['view_types'])

        bind_model = self.env['ir.model']._get(model_name)
        if bind_model:
            act_windows = self.env['ir.actions.act_window'].sudo().search([
                ('binding_model_id', '=', bind_model.id),
            ])
            act_servers = self.env['ir.actions.server'].sudo().search([
                ('binding_model_id', '=', bind_model.id),
            ])
            act_reports = self.env['ir.actions.report'].sudo().search([
                ('binding_model_id', '=', bind_model.id),
            ])
            for actions in (act_windows, act_servers, act_reports):
                for b in actions:
                    label = (b.name or '').strip() or f"{b._name}:{b.id}"
                    permission_key = f"binding:{b._name}:{b.id}"
                    if permission_key not in button_map:
                        button_map[permission_key] = {
                            'key': permission_key,
                            'permission_key': permission_key,
                            'view_types': ['binding'],
                            'view_type': 'binding',
                            'label': label,
                            'name': b.name,
                            'type': 'binding',
                        }

        return list(button_map.values())

    def get_menu_view_buttons(self, menu_id):
        """只读已预生成的模型按钮权限目录（不在打开子菜单时解析视图）。"""
        model_name = self._get_menu_res_model(menu_id)
        if not model_name:
            return []
        return self.env['openerphk.model.button.cache'].get_buttons(model_name)

    def _iter_leaf_act_window_menu_ids(self, menu_ids):
        """展开菜单层级，产出无子菜单且绑定窗口动作的叶子菜单 id。"""
        Menu = self.env['ir.ui.menu'].sudo()
        seeds = [int(m) for m in menu_ids if m]
        all_ids = set()
        stack = list(seeds)
        while stack:
            mid = stack.pop()
            if mid in all_ids:
                continue
            menu = Menu.browse(mid)
            if not menu.exists():
                continue
            all_ids.add(mid)
            stack.extend(menu.child_id.ids)
        for mid in sorted(all_ids):
            menu = Menu.browse(mid)
            if menu.child_id:
                continue
            if self._get_menu_res_model(mid):
                yield mid

    def sync_sub_authority_for_menu_ids(self, menu_ids, checked):
        """外层菜单勾选/一键勾选时，同步其下叶子菜单的子权限（含视图按钮）。"""
        self.ensure_one()
        checked = bool(checked)
        count = 0
        for mid in self._iter_leaf_act_window_menu_ids(menu_ids):
            self.toggle_all_sub_authority(mid, checked, invalidate_cache=False)
            count += 1
        if count:
            self._openerphk_invalidate_view_templates_cache()
        return {'count': count, 'checked': checked}

    def toggle_all_sub_authority(self, menu_id, checked, invalidate_cache=True):
        """子权限「一键勾选/取消」：全量覆盖写入，覆盖此前手动取消的项。"""
        self.ensure_one()
        menu_id = int(menu_id)
        authority = self._get_or_create_model_authority_by_menu(menu_id)
        checked = bool(checked)
        next_data = {
            'openerphk_write': checked,
            'openerphk_create': checked,
            'openerphk_delete': checked,
            'openerphk_export': checked,
        }
        model_name = self._get_menu_res_model(menu_id)
        cache = self.env['openerphk.model.button.cache']
        buttons = []
        if model_name:
            buttons = cache.get_buttons(model_name)
            if checked and not buttons:
                buttons = self._collect_buttons_for_model(model_name)
                if buttons:
                    cache.sync_model(model_name)

        if checked:
            safe_keys = [
                str(b['permission_key'])
                for b in buttons
                if b.get('permission_key')
            ]
            keys_value = json.dumps(safe_keys) if safe_keys else False
        else:
            safe_keys = []
            keys_value = '[]'

        authority.write(dict(next_data, openerphk_button_keys=keys_value))
        if invalidate_cache:
            self._openerphk_invalidate_view_templates_cache()

        return {
            'checked': checked,
            'openerphk_write': next_data['openerphk_write'],
            'openerphk_create': next_data['openerphk_create'],
            'openerphk_delete': next_data['openerphk_delete'],
            'openerphk_export': next_data['openerphk_export'],
            'openerphk_button_keys': safe_keys,
            'buttons': buttons,
        }

    def update_sub_authority_buttons(self, menu_id, button_keys=None):
        """更新菜单按钮权限白名单（勾选才可见）。"""
        authority = self._get_or_create_model_authority_by_menu(menu_id)
        safe_keys = [str(k) for k in (button_keys or []) if k]
        keys_value = json.dumps(safe_keys) if safe_keys else '[]'
        authority.write({'openerphk_button_keys': keys_value})
        self._openerphk_invalidate_view_templates_cache()
        return True

    def get_click_menu_authority_app(self, menu_id):
        """
        获取点击菜单权限
        参数resId, menuId
        :return:{
            'openerphk_write': authority.openerphk_write,
            'openerphk_create': authority.openerphk_create,
            'openerphk_delete': authority.openerphk_delete,
            'openerphk_export': authority.openerphk_export,
        }
        """
        authority = self.env['app.menu.authority'].search([
            ('authority_id', '=', self.id), ('menu_id', '=', menu_id)
        ], limit=1)
        if not authority:
            authority = self.env['app.menu.authority'].create({
                'authority_id': self.id,
                'menu_id': menu_id,
            })
        res = {
            'openerphk_write': authority.openerphk_write,
            'openerphk_create': authority.openerphk_create,
            'openerphk_delete': authority.openerphk_delete,
            'openerphk_export': authority.openerphk_export,
        }
        return res

    def update_sub_authority(self, menu_id, write_data=False):
        """
        更新菜单子权限
        参数resId, menuId， write_data
        :return: boolean
        """
        authority = self._get_or_create_model_authority_by_menu(menu_id)
        if authority and write_data:
            authority.write(write_data)
            self._openerphk_invalidate_view_templates_cache()
            return True
        return False

    def update_authority_app(self, menu_id, mode):
        if mode=="add":
            self.app_menu_ids = [(4, menu_id)]
        elif mode=="delete":
            self.app_menu_ids = [(3, menu_id)]

    def update_sub_authority_app(self, menu_id, write_data=False):
        """
        更新菜单子权限
        参数resId, menuId， write_data
        :return: boolean
        """
        authority = self.env['app.menu.authority'].search([
            ('authority_id', '=', self.id), ('menu_id', '=', menu_id)
        ])
        if authority and write_data:
            authority.write(write_data)
            return True
        return False

    @api.model
    def get_users_menu(self):
        """
        用户获取权限菜单
        :return:
        """
        roles = self.search([('user_ids', 'in', [self.env.uid])])
        if not roles:
            # 当前用户未分配角色：完全按 Odoo 原生菜单
            return {
                "use_native": True,
                "root": [],
                "hide": [],
                "app": [],
            }

        menus = self.env['ir.ui.menu'].load_menus(bool(self.env.context.get('debug')))
        parent_of = _build_menu_parent_map(menus)
        menu_by_id = {}
        for k in menus:
            info = menus[k]
            menu_by_id[_to_int_menu_id(info['id'])] = info

        visible = set()
        for role in roles:
            visible.update(_to_int_menu_id(mid) for mid in role.menu_ids.ids)

        def _add_descendants(mid):
            info = menu_by_id.get(mid)
            if not info:
                return
            for cid in (info.get('children') or []):
                cid_i = _to_int_menu_id(cid)
                if cid_i not in visible:
                    visible.add(cid_i)
                    _add_descendants(cid_i)

        def _add_ancestors(mid):
            pid = parent_of.get(mid)
            if not pid:
                return
            if pid not in visible:
                visible.add(pid)
            _add_ancestors(pid)

        for mid in list(visible):
            _add_descendants(mid)
        for mid in list(visible):
            _add_ancestors(mid)

        root_children = [_to_int_menu_id(cid) for cid in (menus.get('root', {}).get('children') or [])]
        root = [cid for cid in root_children if cid in visible]

        hide = []
        for mid, info in menu_by_id.items():
            if mid in (False, 'root', None):
                continue
            if mid not in visible:
                hide.append(mid)

        app_mix = []
        for role in roles:
            for app_menu in role.app_menu_ids:
                app_authoritys = role.app_authority_ids.search([('menu_id', '=', app_menu.id)])
                app_mix.append({
                    "name": app_menu.name,
                    "write": bool(app_authoritys.filtered(lambda authority: authority.openerphk_write)),
                    "create": bool(app_authoritys.filtered(lambda authority: authority.openerphk_create)),
                    "delete": bool(app_authoritys.filtered(lambda authority: authority.openerphk_delete)),
                    "export": bool(app_authoritys.filtered(lambda authority: authority.openerphk_export)),
                })

        return {
            "root": root,
            "hide": hide,
            "app": app_mix,
        }


    def get_model_access(self, uid, model_name, tree):
        """
        获取用户对应菜单模型的权限
        :return:
        """
        records = self.search([('user_ids', 'in', [uid])])
        if not records:
            return {'flag': 'pass'}

        model_auths = self.env['model.menu.authority'].search([
            ('authority_id', 'in', records.ids),
            ('model_name', '=', model_name),
        ])
        field_auths = self.env['model.field.authority'].search([
            ('authority_id', 'in', records.ids),
            ('model_name', '=', model_name),
        ])

        _field_restricted = False
        _field_perms = {}
        for field_auth in field_auths:
            parsed_fields = _parse_openerphk_field_perms(field_auth.openerphk_field_names)
            if not parsed_fields:
                continue
            _field_restricted = True
            for fname, cfg in parsed_fields.items():
                _field_perms[fname] = _merge_field_perm_cfg(_field_perms.get(fname), cfg)
        field_payload = {
            'field_restricted': _field_restricted,
            'field_perms': _field_perms,
        }

        # 未保存过该模型子权限、且非菜单动作进入：保持原生（字段白名单仍可生效）
        if not model_auths and not self.env.context.get('openerphk_action_id'):
            if _field_restricted:
                return {
                    'flag': 'edit',
                    'openerphk_write': True,
                    'openerphk_create': True,
                    'openerphk_delete': True,
                    'openerphk_export': True,
                    'button_restricted': False,
                    'allowed_button_keys': [],
                    **field_payload,
                }
            return {'flag': 'pass'}

        if not model_auths:
            return {
                'flag': 'edit',
                'openerphk_write': True,
                'openerphk_create': True,
                'openerphk_delete': True,
                'openerphk_export': True,
                'button_restricted': False,
                'allowed_button_keys': [],
                **field_payload,
            }

        _openerphk_write = False
        _openerphk_create = False
        _openerphk_delete = False
        _openerphk_export = False
        _button_restricted = False
        _allowed_button_keys = set()
        for model_auth in model_auths:
            _openerphk_write = _openerphk_write or bool(model_auth.openerphk_write)
            _openerphk_create = _openerphk_create or bool(model_auth.openerphk_create)
            _openerphk_delete = _openerphk_delete or bool(model_auth.openerphk_delete)
            _openerphk_export = _openerphk_export or bool(model_auth.openerphk_export)
            parsed = _parse_openerphk_button_keys(model_auth.openerphk_button_keys)
            if parsed is not None:
                _button_restricted = True
                _allowed_button_keys.update(parsed)

        return {
            'flag': 'edit',
            'openerphk_write': _openerphk_write,
            'openerphk_create': _openerphk_create,
            'openerphk_delete': _openerphk_delete,
            'openerphk_export': _openerphk_export,
            'button_restricted': _button_restricted,
            'allowed_button_keys': list(_allowed_button_keys),
            **field_payload,
        }

    @api.model
    def _skip_model_for_permission_panel(self, model_name):
        """字段/记录权限面板不展示的系统模型（ir.*、mail.*）。"""
        name = (model_name or '').strip()
        return name.startswith(('ir.', 'mail.'))

    @api.model
    def get_models_for_field_permission(self, search=''):
        """字段/记录权限面板：可选业务模型列表（按当前用户语言翻译名称）。"""
        lang = self.env.lang or self.env.user.lang or 'en_US'
        domain = [
            ('transient', '=', False),
            ('model', 'not like', 'ir.%'),
            ('model', 'not like', 'mail.%'),
        ]
        search = (search or '').strip()
        if search:
            domain = [
                '&', '&', '&',
                ('transient', '=', False),
                ('model', 'not like', 'ir.%'),
                ('model', 'not like', 'mail.%'),
                '|', ('model', 'ilike', search), ('name', 'ilike', search),
            ]
        models = self.env['ir.model'].sudo().with_context(lang=lang).search(
            domain, limit=300, order='name',
        )
        result = []
        for m in models:
            if self._skip_model_for_permission_panel(m.model):
                continue
            if m.model not in self.env:
                continue
            if self.env[m.model]._abstract:
                continue
            label = m.name or m.model
            result.append({
                'model': m.model,
                'name': label,
            })
        return result

    def get_fields_for_field_permission(self, model_name):
        """返回模型可配置字段（字段标签按当前用户语言；已按读权限过滤）。"""
        self.ensure_one()
        model_name = (model_name or '').strip()
        if not model_name or model_name not in self.env:
            return []
        lang = self.env.lang or self.env.user.lang or 'en_US'
        Model = self.env[model_name].with_context(lang=lang)
        # fields_get 会按用户语言返回 string，并过滤无读权限的字段
        fields_info = Model.fields_get(attributes=['string', 'type'])
        result = []
        for name, info in fields_info.items():
            if name in ('id', 'display_name'):
                continue
            if name not in Model._fields:
                continue
            label = info.get('string') or name
            ftype = info.get('type') or Model._fields[name].type
            result.append({
                'name': name,
                'string': label,
                'type': ftype,
            })
        result.sort(key=lambda x: (x['string'] or '').lower())
        return result

    def get_model_field_authority(self, model_name):
        """读取角色在某模型上的字段权限。configured=False 表示全部走原生。"""
        self.ensure_one()
        model_name = (model_name or '').strip()
        auth = self.env['model.field.authority'].search([
            ('authority_id', '=', self.id),
            ('model_name', '=', model_name),
        ], limit=1)
        if not auth:
            return {'configured': False, 'field_perms': {}}
        parsed = _parse_openerphk_field_perms(auth.openerphk_field_names)
        if not parsed:
            return {'configured': False, 'field_perms': {}}
        return {'configured': True, 'field_perms': parsed}

    def update_model_field_authority(self, model_name, field_perms=None):
        """保存字段权限。空 dict/None = 清除配置，恢复原生。

        field_perms: {field_name: {enabled, edit, hide, required}}
        仅保存 enabled=True 的字段；未启用字段不写入（走原生）。
        """
        self.ensure_one()
        model_name = (model_name or '').strip()
        if not model_name:
            raise UserError(_('Please select a model.'))
        FieldAuth = self.env['model.field.authority']
        auth = FieldAuth.search([
            ('authority_id', '=', self.id),
            ('model_name', '=', model_name),
        ], limit=1)
        # 兼容旧前端传 list
        if isinstance(field_perms, list):
            field_perms = {
                str(n): {**_empty_field_perm_cfg(), 'edit': True}
                for n in field_perms if n
            }
        safe = {}
        for name, value in (field_perms or {}).items():
            if not name:
                continue
            cfg = _normalize_field_perm_cfg(value)
            if cfg:
                safe[str(name)] = cfg
        if not safe:
            if auth:
                auth.unlink()
            self._openerphk_invalidate_view_templates_cache()
            return {'configured': False, 'field_perms': {}}
        data = json.dumps(safe)
        if auth:
            auth.write({'openerphk_field_names': data})
        else:
            FieldAuth.create({
                'authority_id': self.id,
                'model_name': model_name,
                'openerphk_field_names': data,
            })
        self._openerphk_invalidate_view_templates_cache()
        return {'configured': True, 'field_perms': safe}

    @api.model
    def _parse_record_domain_text(self, model_name, domain_text):
        """将域名文本解析为 Domain；非法则抛 UserError。"""
        text = (domain_text or '').strip() or '[]'
        try:
            raw = safe_eval(text, {
                'uid': self.env.uid,
                'user': self.env.user,
                'True': True,
                'False': False,
                'None': None,
            })
        except Exception as exc:
            raise UserError(_('Invalid record domain: %s') % exc) from exc
        if not isinstance(raw, (list, tuple)):
            raise UserError(_('Record domain must be a list.'))
        if model_name not in self.env:
            raise UserError(_('Unknown model: %s') % model_name)
        try:
            return Domain(list(raw)).optimize_full(self.env[model_name])
        except Exception as exc:
            raise UserError(_('Invalid record domain for model %(model)s: %(err)s') % {
                'model': model_name,
                'err': exc,
            }) from exc

    @api.model
    def get_user_record_domain(self, uid, model_name):
        """用户在模型上的记录域。None = 原生；否则返回 Domain（多角色取并集）。"""
        if not uid or not model_name or model_name not in self.env:
            return None
        if self.env.su:
            return None
        user = self.env['res.users'].browse(uid)
        if not user.exists() or not user._is_internal():
            return None
        # Avoid recursion when reading role/config tables
        ctx = {'openerphk_skip_record_domain': True}
        # Public/portal have no ACL on role config; always read config as sudo
        roles = self.sudo().with_context(**ctx).search([('user_ids', 'in', [uid])])
        if not roles:
            return None
        auths = self.env['model.record.authority'].sudo().with_context(**ctx).search([
            ('authority_id', 'in', roles.ids),
            ('model_name', '=', model_name),
            ('enabled', '=', True),
        ])
        if not auths:
            return None
        domains = []
        for auth in auths:
            try:
                domains.append(self._parse_record_domain_text(model_name, auth.domain))
            except UserError:
                # 脏数据时宁严勿松：不可见
                domains.append(Domain.FALSE)
        if not domains:
            return None
        return Domain.OR(domains)

    def get_model_record_authority(self, model_name):
        """读取角色在某模型上的记录域。enabled=False / 无记录 = 走原生。"""
        self.ensure_one()
        model_name = (model_name or '').strip()
        auth = self.env['model.record.authority'].search([
            ('authority_id', '=', self.id),
            ('model_name', '=', model_name),
        ], limit=1)
        if not auth:
            return {'enabled': False, 'configured': False, 'domain': '[]'}
        return {
            'enabled': bool(auth.enabled),
            'configured': True,
            'domain': auth.domain or '[]',
        }

    def update_model_record_authority(self, model_name, domain=None, enabled=True, configured=None):
        """保存记录域。

        - configured=False：删除配置，完全原生
        - enabled=False：保留域名但不生效（原生）
        - enabled=True：按 domain 过滤
        """
        self.ensure_one()
        model_name = (model_name or '').strip()
        if not model_name:
            raise UserError(_('Please select a model.'))
        RecordAuth = self.env['model.record.authority']
        auth = RecordAuth.search([
            ('authority_id', '=', self.id),
            ('model_name', '=', model_name),
        ], limit=1)
        # 兼容旧参数：configured=False 表示删除
        if configured is False:
            if auth:
                auth.unlink()
            return {'enabled': False, 'configured': False, 'domain': '[]'}
        domain_text = (domain if domain is not None else (auth.domain if auth else '[]'))
        if isinstance(domain_text, (list, tuple)):
            domain_text = repr(list(domain_text))
        domain_text = str(domain_text).strip() or '[]'
        self._parse_record_domain_text(model_name, domain_text)
        vals = {
            'domain': domain_text,
            'enabled': bool(enabled),
        }
        if auth:
            auth.write(vals)
        else:
            RecordAuth.create({
                'authority_id': self.id,
                'model_name': model_name,
                **vals,
            })
        return {
            'enabled': bool(enabled),
            'configured': True,
            'domain': domain_text,
        }


class SubMenuAuthority(models.Model):
    _name = 'sub.menu.authority'

    menu_id = fields.Many2one('ir.ui.menu')
    authority_id = fields.Many2one('openerphk.authority')
    openerphk_write = fields.Boolean('edit', default=True)
    openerphk_create = fields.Boolean('create', default=True)
    openerphk_delete = fields.Boolean('delete', default=True)
    openerphk_export = fields.Boolean('export', default=True)
    openerphk_button_keys = fields.Text('button keys')


class ModelMenuAuthority(models.Model):
    _name = 'model.menu.authority'
    _description = 'Model level permission by role'

    authority_id = fields.Many2one('openerphk.authority', required=True, ondelete='cascade')
    model_name = fields.Char(required=True, index=True)
    openerphk_write = fields.Boolean('edit', default=True)
    openerphk_create = fields.Boolean('create', default=True)
    openerphk_delete = fields.Boolean('delete', default=True)
    openerphk_export = fields.Boolean('export', default=True)
    openerphk_button_keys = fields.Text('button keys')


class ModelFieldAuthority(models.Model):
    """角色 × 模型的字段权限覆盖。

    仅对「启用」的字段生效；未启用字段走原生。
    启用后：edit → readonly 0/1；required → required=1；hide → 隐藏（与 required 互斥）。
    """

    _name = 'model.field.authority'
    _description = 'Model field permission by role'

    authority_id = fields.Many2one('openerphk.authority', required=True, ondelete='cascade')
    model_name = fields.Char(required=True, index=True)
    openerphk_field_names = fields.Text(string='Field Permissions')

    _authority_model_uniq = models.Constraint(
        'UNIQUE(authority_id, model_name)',
        'Field permission must be unique per role and model.',
    )


class ModelRecordAuthority(models.Model):
    """角色 × 模型的记录可见域。

    未启用 / 无记录 = 原生；启用后按 domain 过滤（多角色并集）。
    """

    _name = 'model.record.authority'
    _description = 'Model record permission by role'

    authority_id = fields.Many2one('openerphk.authority', required=True, ondelete='cascade')
    model_name = fields.Char(required=True, index=True)
    enabled = fields.Boolean(string='Enabled', default=True, index=True)
    domain = fields.Text(string='Record Domain', default='[]')

    _authority_model_uniq = models.Constraint(
        'UNIQUE(authority_id, model_name)',
        'Record permission must be unique per role and model.',
    )


class APPMenu(models.Model):
    _name = 'app.menu'

    name = fields.Char('menu name')
    parent_id = fields.Many2one('app.menu')
    child_ids = fields.One2many('app.menu', 'parent_id')


class APPMenuAuthority(models.Model):
    _name = 'app.menu.authority'

    menu_id = fields.Many2one('app.menu')
    authority_id = fields.Many2one('openerphk.authority')
    openerphk_write = fields.Boolean('edit', default=True)
    openerphk_create = fields.Boolean('create', default=True)
    openerphk_delete = fields.Boolean('delete', default=True)
    openerphk_export = fields.Boolean('export', default=True)




_VIEW_CACHE_TYPES = ('list', 'form', 'kanban')
_VIEW_CACHE_TOUCH_FIELDS = {'arch_db', 'arch', 'model', 'type', 'active'}


class ViewExt(models.Model):
    _inherit = 'ir.ui.view'

    def _openerphk_sync_button_registry(self):
        """视图增删改时：按所属模型立即重建按钮权限目录（非打开子菜单时生成）。"""
        models = {
            v.model for v in self
            if v.model and v.type in _VIEW_CACHE_TYPES
        }
        if models:
            self.env['openerphk.model.button.cache'].sync_models(models)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._openerphk_sync_button_registry()
        return records

    def write(self, vals):
        models_before = set()
        if _VIEW_CACHE_TOUCH_FIELDS & set(vals):
            models_before = {
                v.model for v in self
                if v.model and v.type in _VIEW_CACHE_TYPES
            }
        res = super().write(vals)
        if _VIEW_CACHE_TOUCH_FIELDS & set(vals):
            models_after = {
                v.model for v in self
                if v.model and v.type in _VIEW_CACHE_TYPES
            }
            self.env['openerphk.model.button.cache'].sync_models(
                models_before | models_after
            )
        return res

    def unlink(self):
        models = {
            v.model for v in self
            if v.model and v.type in _VIEW_CACHE_TYPES
        }
        res = super().unlink()
        if models:
            self.env['openerphk.model.button.cache'].sync_models(models)
        return res

    def _postprocess_access_rights(self, tree):
        """
        Apply group restrictions: elements with a 'groups' attribute should
        be removed from the view to people who are not members.

        Compute and set on node access rights based on view type. Specific
        views can add additional specific rights like creating columns for
        many2one-based grouping views.
        """
        access = self.env['openerphk.authority'].get_model_access(self.env.uid, tree.get('model_access_rights'), tree)
        # print(access)
        if access.get('flag') == 'edit':
            openerphk_create = '1' if access['openerphk_create'] else '0'
            openerphk_export = '1' if access['openerphk_export'] else '0'
            openerphk_delete = '1' if access['openerphk_delete'] else '0'
            openerphk_write = '1' if access['openerphk_write'] else '0'
            # 如果增删改在视图上本来就设置为0/False的，则不改。
            if tree.get('create') not in ('0', 'False', 'false'):
                tree.set('create', openerphk_create)
            tree.set('export_xlsx', openerphk_export)
            if tree.get('delete') not in ('0', 'False', 'false'):
                tree.set('delete', openerphk_delete)
            if tree.get('edit') not in ('0', 'False', 'false'):
                tree.set('edit', openerphk_write)
            for node in tree.xpath('//button[@name="action_create_record"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@name="action_import_lm_store"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@name="action_import_lm_rival_company"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@name="action_import_lm_product"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@name="action_import_lm_product"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@name="action_create_market_record"]'):
                node.set('invisible', f'0 == {openerphk_create}')
            for node in tree.xpath('//button[@string="新增"]'):
                node.set('invisible', f'0 == {openerphk_create}')

            for node in tree.xpath('//button[@string="删除"]'):
                node.set('invisible', f'0 == {openerphk_delete}')
            for node in tree.xpath('//button[@string="编辑"]'):
                node.set('invisible', f'0 == {openerphk_write}')
            if access.get('button_restricted'):
                allowed = set(access.get('allowed_button_keys') or [])
                for node in tree.xpath('//button'):
                    name = (node.get('name') or '').strip()
                    label = _extract_button_label(node) or name
                    btn_type = (node.get('type') or '').strip() or 'object'
                    if not name and not label:
                        continue
                    key = f"{btn_type}:{(name or label)}"
                    # 兼容旧版 key 格式：type:name:label
                    legacy_key = f"{btn_type}:{name}:{label}"
                    if key not in allowed and legacy_key not in allowed:
                        node.set('invisible', '1')
        if access.get('field_restricted'):
            # 仅覆盖已启用字段；未出现在 field_perms 中的字段保持视图原生属性
            field_perms = access.get('field_perms') or {}
            for node in tree.xpath('.//field[@name]'):
                if _openerphk_field_in_embedded_view(node, tree):
                    continue
                fname = (node.get('name') or '').strip()
                if not fname or fname in ('id', 'display_name'):
                    continue
                cfg = field_perms.get(fname)
                if not cfg or not cfg.get('enabled'):
                    continue
                if cfg.get('hide'):
                    node.set('invisible', '1')
                    node.set('column_invisible', '1')
                    continue
                node.set('readonly', '0' if cfg.get('edit') else '1')
                if cfg.get('required'):
                    node.set('required', '1')
        tree = super()._postprocess_access_rights(tree)
        return tree


class Model(models.AbstractModel):
    _inherit = 'base'

    _date_name = 'date'

    @api.model
    def get_view(self, view_id=None, view_type='form', **options):
        action_id = (
            options.get('action_id')
            or self.env.context.get('action')
            or self.env.context.get('params', {}).get('action')
        )
        result = super(
            Model,
            self.with_context(openerphk_action_id=action_id),
        ).get_view(view_id, view_type, **options)
        return result

    @api.model
    def _search(
        self,
        domain,
        offset=0,
        limit=None,
        order=None,
        *,
        active_test=True,
        bypass_access=False,
    ):
        if not (
            self.env.su
            or bypass_access
            or self.env.context.get('openerphk_skip_record_domain')
        ):
            rec_domain = self.env['openerphk.authority'].get_user_record_domain(
                self.env.uid, self._name,
            )
            if rec_domain is not None:
                domain = Domain(domain) & rec_domain
        return super()._search(
            domain,
            offset=offset,
            limit=limit,
            order=order,
            active_test=active_test,
            bypass_access=bypass_access,
        )

    def _check_access(self, operation):
        result = super()._check_access(operation)
        if (
            self.env.su
            or operation == 'create'
            or not self
            or not any(self._ids)
            or self.env.context.get('openerphk_skip_record_domain')
        ):
            return result
        rec_domain = self.env['openerphk.authority'].get_user_record_domain(
            self.env.uid, self._name,
        )
        if rec_domain is None:
            return result
        allowed = self.sudo().with_context(active_test=False).filtered_domain(rec_domain)
        forbidden = self - allowed
        if not forbidden:
            return result

        def _make_error():
            raise AccessError(_(
                "You are not allowed to access these records according to role record permissions."
            ))

        if result:
            prev_forbidden, make_err = result
            return forbidden | prev_forbidden, make_err
        return forbidden, _make_error

    # @api.model
    # def get_views(self, views, options=None):
    #     """在原生 get_views 结果上最终过滤操作/打印 toolbar。"""
    #     options = options or {}
    #     result = super().get_views(views, options=options)
    #     if not options.get('toolbar'):
    #         return result
    #     perm = self.env['openerphk.authority'].get_user_model_button_permission(self.env.uid, self._name)
    #     if not perm.get('restricted'):
    #         return result
    #     allowed = set(perm.get('allowed_keys') or [])

    #     def _allow(item):
    #         action_type = item.get('type') or ''
    #         action_id = item.get('id')
    #         return f"binding:{action_type}:{action_id}" in allowed

    #     for view_info in (result.get('views') or {}).values():
    #         toolbar = view_info.get('toolbar') or {}
    #         if isinstance(toolbar.get('action'), list):
    #             toolbar['action'] = [it for it in toolbar['action'] if _allow(it)]
    #         if isinstance(toolbar.get('print'), list):
    #             toolbar['print'] = [it for it in toolbar['print'] if _allow(it)]
    #         view_info['toolbar'] = toolbar
    #     return result


_BINDING_CACHE_TOUCH_FIELDS = {'binding_model_id', 'name'}


def _openerphk_binding_models_from_records(records):
    return {
        rec.binding_model_id.model
        for rec in records
        if rec.binding_model_id and rec.binding_model_id.model
    }


def _openerphk_sync_binding_button_registry(env, records):
    models = _openerphk_binding_models_from_records(records)
    if models:
        env['openerphk.model.button.cache'].sync_models(models)


def _openerphk_binding_action_write_after(env, records, vals, models_before):
    if _BINDING_CACHE_TOUCH_FIELDS & set(vals):
        models_after = _openerphk_binding_models_from_records(records)
        env['openerphk.model.button.cache'].sync_models(models_before | models_after)


class IrActionsActWindow(models.Model):
    _inherit = 'ir.actions.act_window'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        _openerphk_sync_binding_button_registry(self.env, records)
        return records

    def write(self, vals):
        models_before = (
            _openerphk_binding_models_from_records(self)
            if _BINDING_CACHE_TOUCH_FIELDS & set(vals) else set()
        )
        res = super().write(vals)
        _openerphk_binding_action_write_after(self.env, self, vals, models_before)
        return res

    def unlink(self):
        models_before = _openerphk_binding_models_from_records(self)
        res = super().unlink()
        if models_before:
            self.env['openerphk.model.button.cache'].sync_models(models_before)
        return res


class IrActionsServer(models.Model):
    _inherit = 'ir.actions.server'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        _openerphk_sync_binding_button_registry(self.env, records)
        return records

    def write(self, vals):
        models_before = (
            _openerphk_binding_models_from_records(self)
            if _BINDING_CACHE_TOUCH_FIELDS & set(vals) else set()
        )
        res = super().write(vals)
        _openerphk_binding_action_write_after(self.env, self, vals, models_before)
        return res

    def unlink(self):
        models_before = _openerphk_binding_models_from_records(self)
        res = super().unlink()
        if models_before:
            self.env['openerphk.model.button.cache'].sync_models(models_before)
        return res


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        _openerphk_sync_binding_button_registry(self.env, records)
        return records

    def write(self, vals):
        models_before = (
            _openerphk_binding_models_from_records(self)
            if _BINDING_CACHE_TOUCH_FIELDS & set(vals) else set()
        )
        res = super().write(vals)
        _openerphk_binding_action_write_after(self.env, self, vals, models_before)
        return res

    def unlink(self):
        models_before = _openerphk_binding_models_from_records(self)
        res = super().unlink()
        if models_before:
            self.env['openerphk.model.button.cache'].sync_models(models_before)
        return res


class IrActionsActions(models.Model):
    _inherit = 'ir.actions.actions'

    @api.model
    def _openerphk_enrich_binding_action_types(self, res):
        """原生 _get_bindings 里 read 未包含 type 字段，无法区分窗口动作与服务器动作等。"""
        ids = set()
        for key in ('action', 'report'):
            for it in res.get(key) or []:
                if not isinstance(it, dict) or it.get('type'):
                    continue
                aid = it.get('id')
                if aid:
                    ids.add(aid)
        if not ids:
            return
        id_type = {
            row.id: row.type
            for row in self.env['ir.actions.actions'].sudo().browse(list(ids))
        }
        for key in ('action', 'report'):
            for it in res.get(key) or []:
                if not isinstance(it, dict) or it.get('type'):
                    continue
                t = id_type.get(it.get('id'))
                if t:
                    it['type'] = t

    @api.model
    def get_bindings(self, model_name):
        """独立过滤操作/打印绑定动作，不依赖视图按钮后处理。"""
        res = super().get_bindings(model_name)
        authority = self.env['openerphk.authority']
        allow_window_ids = authority.get_allowed_act_window_ids(self.env.uid, model_name)
        allow_server_ids = authority.get_allowed_server_action_ids(self.env.uid, model_name)
        allow_report_ids = authority.get_allowed_report_action_ids(self.env.uid, model_name)
        # None 表示未开启按钮限制，保持原生
        if allow_window_ids is None and allow_server_ids is None and allow_report_ids is None:
            return res
        self._openerphk_enrich_binding_action_types(res)
        if isinstance(res.get('action'), list):
            filtered_actions = []
            for it in res['action']:
                t = it.get('type')
                aid = it.get('id')
                if t == 'ir.actions.act_window':
                    if allow_window_ids is None or aid in allow_window_ids:
                        filtered_actions.append(it)
                elif t == 'ir.actions.server':
                    if allow_server_ids is None or aid in allow_server_ids:
                        filtered_actions.append(it)
                else:
                    filtered_actions.append(it)
            res['action'] = filtered_actions
        # get_bindings 使用 binding 的键名 report，视图层再映射为 toolbar.print
        if isinstance(res.get('report'), list):
            if allow_report_ids is not None:
                res['report'] = [it for it in res['report'] if it.get('id') in allow_report_ids]
        return res