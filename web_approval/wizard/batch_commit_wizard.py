# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class BatchCommitWizard(models.TransientModel):
    _name = 'web.approval.commit.batch.wizard'
    _description = 'Batch Submit Approval Wizard'

    model_name = fields.Char(string='Document Model', readonly=True)
    line_ids = fields.One2many(
        'web.approval.commit.batch.wizard.line', 'wizard_id', string='Records')
    need_count = fields.Integer(string='To Submit', compute='_compute_counts')
    skip_count = fields.Integer(string='Skipped', compute='_compute_counts')

    @api.depends('line_ids.state')
    def _compute_counts(self):
        for wiz in self:
            wiz.need_count = len(wiz.line_ids.filtered(lambda l: l.state == 'commit'))
            wiz.skip_count = len(wiz.line_ids.filtered(lambda l: l.state == 'skip'))

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        active_model = self.env.context.get('active_model')
        active_ids = self.env.context.get('active_ids', [])
        if not active_model or not active_ids:
            return res

        lines = []
        if active_model == 'web.approval.instance':
            # 从审批实例列表发起：直接批量提交待提交的实例
            res['model_name'] = _('Approval Instances')
            for inst in self.env[active_model].browse(active_ids):
                state, reason, name = self._instance_commit_info(inst)
                lines.append((0, 0, {
                    'res_model': 'web.approval.instance',
                    'res_id': inst.id,
                    'name': name,
                    'state': state,
                    'reason': reason,
                }))
            res['line_ids'] = lines
            return res

        # 从单据列表发起：逐条判断是否可提交
        records = self.env[active_model].browse(active_ids)
        rec_name = getattr(records, '_rec_name', None) or 'display_name'
        for rec in records:
            name = getattr(rec, rec_name, False) or str(rec.id)
            state, reason = self._record_commit_info(active_model, rec.id)
            lines.append((0, 0, {
                'res_model': active_model,
                'res_id': rec.id,
                'name': name,
                'state': state,
                'reason': reason,
            }))
        res['line_ids'] = lines
        res['model_name'] = self.env['ir.model'].sudo().search(
            [('model', '=', active_model)], limit=1).name or active_model
        return res

    def _record_commit_info(self, res_model, res_id):
        """判断单据是否可以提交审批。

        审批流选择与单独提交向导完全一致
        （见 web.approval.commit.wizard._get_available_flow）。

        :return: (state, reason)，state 为 'commit' / 'skip'
        """
        flow = self.env['web.approval.commit.wizard']._get_available_flow(
            res_id, res_model)
        if not flow:
            return 'skip', _('No eligible approval flow')
        instance_obj = self.env['web.approval.instance']
        if instance_obj.search([
            ('res_model', '=', res_model), ('res_id', '=', res_id),
            ('state', '=', 'approvaling'),
        ], limit=1):
            return 'skip', _('Already in approval')
        if instance_obj.search([
            ('res_model', '=', res_model), ('res_id', '=', res_id),
            ('state', '=', 'done'),
        ], limit=1):
            return 'skip', _('Approval completed')
        return 'commit', flow.name

    def _instance_commit_info(self, instance):
        """判断审批实例是否可提交。

        :return: (state, reason, name)
        """
        if instance.state == 'approvaling':
            return 'skip', _('Already in approval'), self._instance_record_name(instance)
        if instance.state == 'done':
            return 'skip', _('Approval completed'), self._instance_record_name(instance)
        if instance.state not in ('draft', 'cancel', 'refuse'):
            return 'skip', _('Cannot be submitted in current state'), self._instance_record_name(instance)
        return 'commit', instance.flow_id.name, self._instance_record_name(instance)

    def _instance_record_name(self, instance):
        """审批实例对应单据的显示名"""
        try:
            record = self.env[instance.res_model].browse(instance.res_id)
            rec_name = getattr(record, '_rec_name', None) or 'display_name'
            return getattr(record, rec_name, False) or str(instance.res_id)
        except Exception:
            return str(instance.res_id)

    def btn_batch_commit(self):
        """批量提交审批"""
        lines = self.line_ids.filtered(lambda l: l.state == 'commit')
        if not lines:
            raise ValidationError(_('No records to submit.'))

        success = 0
        skip_now = 0
        errors = []
        for line in lines:
            try:
                if line.res_model == 'web.approval.instance':
                    instance = self.env['web.approval.instance'].browse(line.res_id)
                    if not instance or instance.state in ('approvaling', 'done'):
                        # 预览后状态已变化，跳过
                        skip_now += 1
                        continue
                    self._submit_instance(instance)
                else:
                    # 重新校验，防止预览后记录已被提交/完成
                    state, _reason = self._record_commit_info(
                        line.res_model, line.res_id)
                    if state != 'commit':
                        skip_now += 1
                        continue
                    self._submit_record(line.res_model, line.res_id)
                success += 1
            except Exception as e:
                _logger.error(
                    'web_approval: batch commit failed for %s/%s: %s',
                    line.res_model, line.res_id, e)
                errors.append(f'{line.name}: {e}')

        message = _('Success: %(success)d, Skipped: %(skipped)d.',
                    success=success,
                    skipped=skip_now + len(self.line_ids) - len(lines))
        if errors:
            message += '\n' + _('Errors:') + '\n' + '\n'.join(errors[:10])

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Batch Submit Result'),
                'message': message,
                'type': 'success' if not errors else 'warning',
                'sticky': True,
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def _submit_record(self, res_model, res_id):
        """提交单个单据审批（复用单条提交向导的完整逻辑）"""
        # 审批流选择与单独提交向导完全一致
        # （见 web.approval.commit.wizard._get_available_flow）
        flow = self.env['web.approval.commit.wizard']._get_available_flow(
            res_id, res_model)
        if not flow:
            raise ValidationError(_('No eligible approval flow for this record.'))

        instance_obj = self.env['web.approval.instance']
        # 并发保护：确认瞬间记录已处于审批中或已完成，则不再创建/提交
        if instance_obj.search([
            ('res_model', '=', res_model), ('res_id', '=', res_id),
            ('state', 'in', ['approvaling', 'done']),
        ], limit=1):
            return
        instance = instance_obj.search([
            ('res_model', '=', res_model), ('res_id', '=', res_id),
            ('state', 'in', ['draft', 'cancel', 'refuse']),
        ], limit=1, order='id desc')

        commit_wizard = self.env['web.approval.commit.wizard']
        # 预填 node_ids 与审批行（不创建审批实例）
        dummy = commit_wizard.new({
            'flow_id': flow.id,
            'res_id': res_id,
            'res_model': res_model,
        })
        node_ids, line_ids = dummy._prepare_commit_lines_from_flow(
            flow, res_model, res_id)

        vals = {
            'flow_id': flow.id,
            'res_id': res_id,
            'res_model': res_model,
            'node_ids': node_ids,
            'line_ids': line_ids,
        }
        if instance:
            vals['instance_id'] = instance.id
        commit_wizard.create(vals).btn_commit()

    def _submit_instance(self, instance):
        """提交一个待提交的审批实例"""
        if instance.state == 'approvaling':
            return
        flow = instance.flow_id
        res_model = instance.res_model
        res_id = instance.res_id
        commit_wizard = self.env['web.approval.commit.wizard']
        dummy = commit_wizard.new({
            'flow_id': flow.id,
            'res_id': res_id,
            'res_model': res_model,
        })
        node_ids, line_ids = dummy._prepare_commit_lines_from_flow(
            flow, res_model, res_id)
        commit_wizard.create({
            'flow_id': flow.id,
            'res_id': res_id,
            'res_model': res_model,
            'instance_id': instance.id,
            'node_ids': node_ids,
            'line_ids': line_ids,
        }).btn_commit()


class BatchCommitWizardLine(models.TransientModel):
    _name = 'web.approval.commit.batch.wizard.line'
    _description = 'Batch Submit Approval Wizard Line'

    wizard_id = fields.Many2one('web.approval.commit.batch.wizard')
    res_model = fields.Char('Model')
    res_id = fields.Integer('Record ID')
    name = fields.Char('Record')
    state = fields.Selection([
        ('commit', 'To Submit'),
        ('skip', 'Skipped'),
    ], string='Status')
    reason = fields.Char('Reason')
