# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError


class OpenerpHkResUsers(models.Model):
    _inherit = 'res.users'
    usr_name = fields.Char(string="name")
    sex = fields.Selection([('male', 'male'), ('female', 'female')], string="gender")
    work_phone = fields.Char(string="work phone")
    work_address = fields.Char(string="workplace")
    user_state = fields.Selection([('normal', 'normal'), ('disabled', 'disabled')], string="state", default="normal")

    authority_ids = fields.Many2many('openerphk.authority', string='User Permissions',
                                     relation='res_user_openerphk_authority_rel',
                                     column1='user_id', column2='authority_id', ondelete='restrict')
    has_allocate_authority = fields.Boolean(string="Assign Role", compute="_compute_has_allocate_authority", store=True)
    authority_id = fields.Many2one('openerphk.authority', string='Role')

    authority_role_names = fields.Char(
        string='Role',
        compute='_compute_authority_role_names',
        search='_search_authority_role_names',
    )

    @api.depends('authority_ids', 'authority_ids.name')
    def _compute_authority_role_names(self):
        for rec in self:
            rec.authority_role_names = ', '.join(rec.authority_ids.mapped('name')) or ''

    def _search_authority_role_names(self, operator, value):
        if operator not in ('ilike', 'like', '=', '!=') or not value:
            return [('id', '=', False)]
        roles = self.env['openerphk.authority'].search([('name', operator, value)])
        if not roles:
            return [('id', '=', False)]
        return [('authority_ids', 'in', roles.ids)]

    @api.depends('authority_ids')
    def _compute_has_allocate_authority(self):
        for rec in self:
            rec.has_allocate_authority = bool(rec.authority_ids)

    def allocate_roles(self):
        self.ensure_one()
        return {
            'name': 'Assign Roles',
            'view_mode': 'form',
            'res_model': 'res.users',
            'type': 'ir.actions.act_window',
            'views': [
                [self.env.ref('maidoo_access_control.openerphk_res_users_authority_form').id, 'form']
            ],
            'res_id': self.id,
            'target': 'new'
        }

    @api.model
    def search_panel_select_range(self, field_name, **kwargs):
        if self._context.get('permission') and field_name == 'authority_id':
            return {
                "parent_field": "parent_id",
                "values": self.env['openerphk.authority'].search([]).mapped(lambda x: {
                    'id': x.id,
                    'display_name': x.name,
                    'parent_id': False,
                    '__count': self.env['res.users'].search_count([('authority_ids', '=', x.id)]),

                })
            }
        else:
            return super().search_panel_select_range(field_name, **kwargs)

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        if self._context.get('permission'):
            for i in domain:
                if isinstance(i, list) and len(i) == 3:
                    if i[0] == 'authority_id':
                        i[0] = 'authority_ids'
            return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order, count_limit=count_limit)

        else:
            return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order, count_limit=count_limit)

    def _raise_if_admin_gets_role(self, vals_list_or_self, assigning):
        if not assigning:
            return
        forbidden = self.env['openerphk.authority']._users_forbidden_for_roles()
        users = vals_list_or_self
        if users & forbidden:
            raise UserError(_('Administrator (admin) cannot be assigned to any role.'))

    def _authority_commands_assign(self, commands):
        if not commands:
            return False
        if isinstance(commands, int):
            return True
        for cmd in commands:
            if isinstance(cmd, int):
                return True
            if isinstance(cmd, (list, tuple)) and cmd and cmd[0] in (4, 6) and (cmd[0] == 4 or (len(cmd) > 2 and cmd[2])):
                return True
        return False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if (vals.get('login') == 'admin') and (self._authority_commands_assign(vals.get('authority_ids')) or vals.get('authority_id')):
                raise UserError(_('Administrator (admin) cannot be assigned to any role.'))
        return super().create(vals_list)

    def write(self, vals):
        assigning = self._authority_commands_assign(vals.get('authority_ids')) or bool(vals.get('authority_id'))
        if assigning:
            self._raise_if_admin_gets_role(self, True)
        return super().write(vals)
