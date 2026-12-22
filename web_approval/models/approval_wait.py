# -*- coding: utf-8 -*-
from odoo import fields, models, api


class ApprovalWait(models.Model):
    _name = 'web.approval.wait'
    _description = 'My Pending Approvals'
    _auto = False

    model_name = fields.Char('Model Name')
    res_model = fields.Char('Model')
    count = fields.Integer('Record Count')
    res_ids = fields.Char('Record IDs')
    form_view_id = fields.Integer()
    tree_view_id = fields.Integer()

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        log_obj = self.env['web.approval.log']
        step_obj = self.env['web.approval.step']
        model_obj = self.env['ir.model'].sudo()
        approval_model_obj = self.env['web.approval.model'].sudo()

        employee_id = self.env.user.employee_id.id
        if not employee_id:
            return {'length': 0, 'records': []}

        result = []
        index = 1
        for step in step_obj.search([
            ('state', '=', 'active'),
            ('employee_ids', 'in', [employee_id]),
        ]):
            instance = step.instance_id
            # 仅当前批号的审批中实例（排除取消/已完成/重新发起的旧批号）
            if instance.state != 'approvaling':
                continue
            if step.sequence != instance.sequence:
                continue
            # 当前用户已审批过该步骤（含同节点重复审批、转签记录）
            if log_obj.search([('step_id', '=', step.id), ('employee_id', '=', employee_id)]):
                continue

            res_model = step.res_model
            res_id = step.res_id

            res = list(filter(lambda x: x['res_model'] == res_model, result))
            if res:
                res = res[0]
                if res_id not in res['res_ids']:
                    res['res_ids'].append(res_id)
            else:
                result.append({
                    'id': index,
                    'model_name': model_obj.search([('model', '=', res_model)]).name,
                    'res_model': res_model,
                    'res_ids': [res_id]
                })
                index += 1

        for res in result:
            approval_model = approval_model_obj.search([('model_name', '=', res['res_model'])])
            form_view_id = False
            tree_view_id = False
            if approval_model.form_view_ids:
                form_view_id = approval_model.form_view_ids[0].id
            if approval_model.tree_view_id:
                tree_view_id = approval_model.tree_view_id.id

            res.update({
                'res_ids': ','.join(map(str, res['res_ids'])),
                'count': len(res['res_ids']),
                'tree_view_id': tree_view_id,
                'form_view_id': form_view_id
            })

        return {
            'length': len(result),
            'records': result,
        }

    def action_view_approval(self):
        ctx = self.env.context
        res_ids = list(map(int, ctx['res_ids'].split(',')))
        res_model = ctx['res_model']
        model_name = ctx['model_name']
        tree_view_id = ctx['tree_view_id']
        form_view_id = ctx['form_view_id']

        # if len(res_ids) == 1:
        #     return {
        #         'name': model_name,
        #         'type': 'ir.actions.act_window',
        #         'view_mode': 'form',
        #         'res_model': res_model,
        #         'res_id': res_ids[0],
        #         'views': [(form_view_id, 'form')],
        #         'context': {'approval_access_rule_pass': True}
        #     }

        return {
            'name': model_name,
            'type': 'ir.actions.act_window',
            'view_mode': 'tree,form',
            'res_model': res_model,
            'views': [[tree_view_id, 'list'], [form_view_id, 'form']],
            'domain': [['id', 'in', res_ids]],
            'context': {'approval_access_rule_pass': True}
        }


