# -*- coding: utf-8 -*-
from odoo import models, api, tools


class ModelAccess(models.Model):
    _inherit = 'ir.model.access'

    @api.model
    @tools.ormcache('self.env.uid', 'self.env.su', 'model', 'mode', 'raise_exception', 'self.env.context.get("lang")')
    def check(self, model, mode='read', raise_exception=True):
        if mode == 'read' and 'approval_access_rule_pass' in self.env.context and self.env.context['approval_access_rule_pass']:
            return True

        return super(ModelAccess, self).check(model, mode=mode, raise_exception=raise_exception)




