# -*- coding: utf-8 -*-
from odoo import fields, models, api
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval


class ApprovalLink(models.Model):
    _name = 'web.approval.link'
    _description = 'Node Transition'

    flow_id = fields.Many2one('web.approval.flow', string='Approval Flow', ondelete='cascade')

    model_id = fields.Many2one(related='flow_id.model_id', string='Model', store=True)
    model_name = fields.Char(related='flow_id.model_name', string='Model Name', store=True)

    source_node_id = fields.Many2one('web.approval.node', 'Source Node', ondelete='cascade', required=True)
    target_node_id = fields.Many2one('web.approval.node', 'Target Node', ondelete='cascade', required=True)
    condition = fields.Text('Condition', help='Domain format string')

    source_port = fields.Char()
    target_port = fields.Char()
    graph_id = fields.Char()

    @api.constrains('condition')
    def _check_condition(self):
        for link in self:
            res = self.check_condition(link.model_name, link.condition)
            if not res['state']:
                raise ValidationError(res['msg'])

        return True

    @api.model_create_multi
    def create(self, vals_list):
        """默认graph_id和连接桩id"""
        for vals in vals_list:
            vals['source_port'] = vals.get('source_port') or 'port_right'
            vals['target_port'] = vals.get('target_port') or 'port_left'

        links = super(ApprovalLink, self).create(vals_list)
        for link, vals in zip(links, vals_list):
            if not vals.get('graph_id'):
                link.graph_id = 'link_%s' % link.id

        return links

    def unlink(self):
        for res in self:
            if res.flow_id.state != 'draft':
                raise ValidationError('Cannot delete node transitions in non-draft status!')

        return super(ApprovalLink, self).unlink()

    @api.model
    def check_condition(self, model_name, condition):
        """验证条件字段是否存在"""
        if not condition:
            return {'state': 1}

        try:
            condition = safe_eval(condition)
        except ValueError:
            return {'state': 0, 'msg': 'Condition parsing error'}

        try:
            self.env[model_name].search(condition)
        except (ValueError, AssertionError):
            return {'state': 0, 'msg': 'Field name error'}

        return {'state': 1}

