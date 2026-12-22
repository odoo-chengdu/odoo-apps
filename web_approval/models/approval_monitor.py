# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ApprovalMonitor(models.Model):
    _name = 'web.approval.monitor'
    _description = 'Approval Monitor'
    _auto = False

    flow_id = fields.Integer(string='Approval Flow')
    flow_name = fields.Char(string='Approval Flow Name')
    model_name = fields.Char(string='Model Name')
    res_model = fields.Char(string='Model')
    count = fields.Integer(string='Record Count')
    res_ids = fields.Char(string='Record IDs')
    form_view_id = fields.Integer()
    tree_view_id = fields.Integer()

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        step_obj = self.env['web.approval.step'].sudo()
        model_obj = self.env['ir.model'].sudo()
        approval_model_obj = self.env['web.approval.model'].sudo()

        groups = {}
        for step in step_obj.search([
            ('state', '=', 'active'),
            ('instance_id.state', '=', 'approvaling'),
        ]):
            instance = step.instance_id
            if instance.state == 'cancel' or not instance.flow_id:
                continue

            flow = instance.flow_id
            res_model = step.res_model
            res_id = step.res_id
            key = (flow.id, res_model)

            if key not in groups:
                ir_model = model_obj.search([('model', '=', res_model)], limit=1)
                groups[key] = {
                    'flow_id': flow.id,
                    'flow_name': flow.name,
                    'model_name': ir_model.name or res_model,
                    'res_model': res_model,
                    'res_ids': set(),
                }
            groups[key]['res_ids'].add(res_id)

        result = []
        for index, group in enumerate(groups.values(), start=1):
            approval_model = approval_model_obj.search(
                [('model_name', '=', group['res_model'])], limit=1
            )
            form_view_id = False
            tree_view_id = False
            if approval_model.form_view_ids:
                form_view_id = approval_model.form_view_ids[0].id
            if approval_model.tree_view_id:
                tree_view_id = approval_model.tree_view_id.id

            res_ids = sorted(group['res_ids'])
            result.append({
                'id': index,
                'flow_id': group['flow_id'],
                'flow_name': group['flow_name'],
                'model_name': group['model_name'],
                'res_model': group['res_model'],
                'res_ids': ','.join(map(str, res_ids)),
                'count': len(res_ids),
                'tree_view_id': tree_view_id,
                'form_view_id': form_view_id,
            })

        result.sort(key=lambda r: (r['flow_name'] or '', r['model_name'] or ''))

        return {
            'length': len(result),
            'records': result,
        }

    def action_view_approval(self):
        ctx = self.env.context
        res_ids = list(map(int, ctx['res_ids'].split(',')))
        res_model = ctx['res_model']
        title = ctx.get('flow_name') or ctx.get('model_name')
        tree_view_id = ctx['tree_view_id']
        form_view_id = ctx['form_view_id']

        return {
            'name': title,
            'type': 'ir.actions.act_window',
            'view_mode': 'list,form',
            'res_model': res_model,
            'views': [[tree_view_id, 'list'], [form_view_id, 'form']],
            'domain': [['id', 'in', res_ids]],
            'context': {'approval_access_rule_pass': True},
        }
