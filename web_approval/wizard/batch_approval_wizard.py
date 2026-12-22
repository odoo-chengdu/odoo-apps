# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class BatchApprovalWizard(models.TransientModel):
    _name = 'web.approval.batch.wizard'
    _description = 'Batch Approval Wizard'

    action = fields.Selection([
        ('accept', 'Approve'),
        ('refuse', 'Reject'),
    ], string='Action', required=True, default='accept')
    proposal = fields.Text(string='Comment')
    need_approval_ids = fields.Html(string='Needs Your Approval', readonly=True)
    no_approval_ids = fields.Html(string='Already Processed', readonly=True)
    need_count = fields.Integer(string='Pending Count', readonly=True)
    skip_count = fields.Integer(string='Skipped Count', readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        active_model = self.env.context.get('active_model')
        active_ids = self.env.context.get('active_ids', [])
        employee_id = self.env.user.employee_id.id

        need_lines = []
        skip_lines = []
        need_count = 0
        skip_count = 0

        if active_model and active_ids:
            records = self.env[active_model].browse(active_ids)
            rec_name = records._rec_name if hasattr(records, '_rec_name') else 'display_name'
            step_obj = self.env['web.approval.step']
            log_obj = self.env['web.approval.log']
            instance_obj = self.env['web.approval.instance']

            for rec in records:
                name = getattr(rec, rec_name, str(rec.id)) or str(rec.id)

                instance = instance_obj.search([
                    ('res_model', '=', active_model),
                    ('res_id', '=', rec.id),
                    ('state', '=', 'approvaling'),
                ], limit=1)
                if not instance:
                    skip_lines.append(f'{name}')
                    skip_count += 1
                    continue

                sequence = instance.sequence
                steps = step_obj.search([
                    ('instance_id', '=', instance.id),
                    ('sequence', '=', sequence),
                    ('state', '=', 'active'),
                    ('employee_ids', 'in', employee_id),
                ])
                if not steps:
                    skip_lines.append(f'{name}')
                    skip_count += 1
                    continue

                # 提交审批的人如果在审批节点里面，自动跳过
                if instance.create_uid.id == self.env.uid:
                    skip_lines.append(f'{name}')
                    skip_count += 1
                    continue

                flow = instance.flow_id
                dont_repeat = flow.model_id.dont_repeat_approval
                already_done = False
                if dont_repeat:
                    already_done = bool(log_obj.search([
                        ('instance_id', '=', instance.id),
                        ('sequence', '=', sequence),
                        ('employee_id', '=', employee_id),
                        ('action', '!=', ['commit', 'cancel']),
                    ]))
                else:
                    already_done = bool(log_obj.search([
                        ('instance_id', '=', instance.id),
                        ('sequence', '=', sequence),
                        ('step_id', '=', steps[0].id),
                        ('employee_id', '=', employee_id),
                    ]))

                if already_done:
                    skip_lines.append(f'{name}')
                    skip_count += 1
                else:
                    need_lines.append(f'{name}')
                    need_count += 1

        res['need_approval_ids'] = '\n'.join(need_lines)
        res['no_approval_ids'] = '\n'.join(skip_lines)
        res['need_count'] = need_count
        res['skip_count'] = skip_count
        return res

    def btn_batch_approval(self):
        self.ensure_one()
        step_obj = self.env['web.approval.step']
        log_obj = self.env['web.approval.log']
        instance_obj = self.env['web.approval.instance']

        active_model = self.env.context.get('active_model')
        active_ids = self.env.context.get('active_ids', [])
        if not active_model or not active_ids:
            raise ValidationError(_('No records selected.'))

        action = self.action
        proposal = self.proposal
        employee_id = self.env.user.employee_id.id
        success = 0
        skipped = 0
        errors = []

        for res_id in active_ids:
            try:
                instance = instance_obj.search([
                    ('res_model', '=', active_model),
                    ('res_id', '=', res_id),
                    ('state', '=', 'approvaling'),
                ], limit=1)
                if not instance:
                    skipped += 1
                    continue

                sequence = instance.sequence
                instance_id = instance.id
                steps = step_obj.search([
                    ('instance_id', '=', instance_id),
                    ('sequence', '=', sequence),
                    ('state', '=', 'active'),
                    ('employee_ids', 'in', employee_id),
                ])
                if not steps:
                    skipped += 1
                    continue

                # 提交审批的人如果在审批节点里面，自动跳过
                if instance.create_uid.id == self.env.uid:
                    skipped += 1
                    continue

                cur_step = steps[0]
                cur_step_id = cur_step.id
                flow = instance.flow_id
                dont_repeat_approval = flow.model_id.dont_repeat_approval

                # 检查是否已审批
                if dont_repeat_approval:
                    if log_obj.search([
                        ('instance_id', '=', instance_id),
                        ('sequence', '=', sequence),
                        ('employee_id', '=', employee_id),
                        ('action', '!=', ['commit', 'cancel']),
                    ]):
                        skipped += 1
                        continue
                else:
                    if log_obj.search([
                        ('instance_id', '=', instance_id),
                        ('sequence', '=', sequence),
                        ('step_id', '=', cur_step_id),
                        ('employee_id', '=', employee_id),
                    ]):
                        skipped += 1
                        continue

                # 记录审批日志
                log_obj.create({
                    'instance_id': instance_id,
                    'step_id': cur_step_id,
                    'action': action,
                    'proposal': proposal,
                    'employee_id': employee_id,
                })

                if action == 'accept':
                    # 同一个人多个节点只需要审批一次：自动补签其他节点
                    if dont_repeat_approval:
                        for step in step_obj.search([
                                ('instance_id', '=', instance_id),
                                ('sequence', '=', sequence),
                                ('id', '!=', cur_step_id),
                                ('employee_ids', '=', [employee_id]),
                                ('ttype', 'not in', ['start', 'end']),
                        ]):
                            log_obj.create({
                                'instance_id': instance_id,
                                'step_id': step.id,
                                'employee_id': employee_id,
                                'action': action,
                                'is_repeat': True,
                            })
                    cur_step.active_next_step()
                elif action == 'refuse':
                    instance.state = 'refuse'
                    cur_step.state = 'refuse'

                    # 执行驳回动作
                    res_model = instance.res_model
                    res = self.env[res_model].with_context(
                        approval_access_rule_pass=1).browse(res_id)
                    refuse_action = flow.approval_refuse_auto_run
                    if refuse_action:
                        for action_one in refuse_action.split(','):
                            method = getattr(res.sudo(), action_one, None)
                            if method:
                                method()

                success += 1
            except Exception as e:
                errors.append(f'ID {res_id}: {str(e)}')
                _logger.error(f"Batch approval error for {active_model}/{res_id}: {e}")

        message = _('Success: %(success)d, Skipped: %(skipped)d.',
                    success=success, skipped=skipped)
        if errors:
            message += '\n' + _('Errors:') + '\n' + '\n'.join(errors[:10])

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Batch Approval Result'),
                'message': message,
                'type': 'success' if not errors else 'warning',
                'sticky': True,
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }
