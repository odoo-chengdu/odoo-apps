# -*- coding: utf-8 -*-
from odoo import models


class Rule(models.Model):
    _inherit = 'ir.rule'

    def _compute_domain_keys(self):
        return ['allowed_company_ids', 'approval_access_rule_pass']

    def _get_rules(self, model_name, mode='read'):
        if 'approval_access_rule_pass' in self.env.context and self.env.context['approval_access_rule_pass']:
            return self.browse(())

        return super()._get_rules(model_name, mode)

