# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import base64
import xlrd


class ImportAuthorityWizard(models.TransientModel):
    _name = 'import.authority.wizard'
    _description = 'import wizard'

    file = fields.Binary(string='Excel File')
    filename = fields.Char()
    authority_id = fields.Many2one('openerphk.authority', string='permission')

    def action_confirm(self):
        self.ensure_one()
        if not self.file:
            raise ValidationError(_('Please upload a file before importing.'))
        # Odoo 20 BinaryValue exposes raw bytes via .content; older series store base64.
        data = self.file
        if hasattr(data, 'content'):
            xls = bytes(data.content)
        else:
            raw = data
            if isinstance(raw, memoryview):
                raw = raw.tobytes()
            if isinstance(raw, str):
                raw = raw.encode('ascii', errors='ignore')
            try:
                pad = (-len(raw)) % 4
                xls = base64.b64decode(raw + b'=' * pad)
            except Exception:
                xls = bytes(raw)
        try:
            book = xlrd.open_workbook(file_contents=xls, encoding_override='utf-8')
        except Exception as e:
            raise ValidationError(_('Could not parse the file. Please contact an administrator.'))
        sheet = book.sheet_by_index(0)
        if self._context.get('import_type', '') == 'user':
            self.parse_user_data(sheet)
        if self._context.get('import_type', '') == 'group':
            self.parse_group_data(sheet)

    def parse_group_data(self, sheet):
        """
        [Group Name]
        """
        error = ''
        group_env = self.env['res.groups'].sudo()
        for row in range(1, sheet.nrows):
            val = sheet.row_values(row)
            groups = group_env.search([('name', '=', val[0])], limit=1)
            if not groups:
                error += _('Row %(row)s: group not found: %(name)s\n') % {'row': row, 'name': val[0]}
            else:
                for user in groups.mapped('user_ids'):
                    self.authority_id.user_ids = [(4, user.id)]

        if error:
            raise ValidationError(error)

    def parse_user_data(self, sheet):
        """
        [Name, Login]
        """
        error = ''
        user_env = self.env['res.users'].sudo()
        for row in range(1, sheet.nrows):
            val = sheet.row_values(row)
            user = user_env.search([('name', '=', val[0]), ('login', '=', val[1])], limit=1)
            if not user:
                error += _('Row %(row)s: user not found: %(name)s\n') % {'row': row, 'name': val[0]}
            else:
                self.authority_id.user_ids = [(4, user.id)]

        if error:
            raise ValidationError(error)
