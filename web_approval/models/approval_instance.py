# -*- coding: utf-8 -*-
import datetime
import json
import logging

import pytz
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools import html2plaintext
from .approval_log import APPROVAL_ACTIONS
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval
from odoo.tools import DEFAULT_SERVER_DATETIME_FORMAT as DATETIME_FORMAT

STATES = [
    ('draft', 'Pending Submission'),
    ('approvaling', 'In Approval'),
    ('done', 'Completed'),
    ('cancel', 'Cancelled'),
    ('refuse', 'Rejected'),
    ('pause', 'Paused'),  # deprecated
    ('abort', 'Aborted'),  # deprecated
]
_logger = logging.getLogger(__name__)


class ApprovalInstance(models.Model):
    _name = 'web.approval.instance'
    _description = 'Approval Instance'
    _order = 'id desc'

    flow_id = fields.Many2one('web.approval.flow', 'Approval Flow', ondelete='cascade')
    res_model = fields.Char('Model', index=1)
    res_id = fields.Integer('Record ID', index=1)
    multi_stage_field_id = fields.Many2one('ir.model.fields', 'Multi-stage Approval Field', index=1)
    multi_stage_value = fields.Char('Multi-stage Approval Field Value', index=1)
    state = fields.Selection(STATES, 'Approval Status', default='draft')

    step_ids = fields.One2many('web.approval.step', 'instance_id', 'Approval Details')
    log_ids = fields.One2many('web.approval.log', 'instance_id', 'Approval Log')
    step_log_ids = fields.One2many('web.approval.log', 'instance_id', 'Approval Log',
                                   domain=[('action', 'not in', ['commit', 'end'])])
    all_node_ids = fields.Char('All Nodes', compute='_compute_all_node_ids', store=1)
    sequence = fields.Integer('Batch No.', default=0)

    model_name = fields.Char('Document', compute='_compute_model_name', store=1)
    current_step_ids = fields.One2many('web.approval.step', string='Current Approval Details', compute='_compute_current_step_ids')
    active = fields.Boolean(string='Archive', default=True)
    company_id = fields.Many2one(
        'res.company', string='Company', index=True, required=False,
    )


    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('company_id'):
                res_model = vals.get('res_model')
                res_id = vals.get('res_id')
                cid = False
                if res_model and res_id and res_model in self.env:
                    rec = self.env[res_model].browse(res_id)
                    if rec.exists() and hasattr(rec, 'company_id') and rec.company_id:
                        cid = rec.company_id.id
                vals['company_id'] = cid or self.env.company.id
        return super().create(vals_list)

    def write(self, vals):
        """发送审批完成邮件、发送驳回邮件"""
        result = super().write(vals)

        state = vals.get('state')
        if state == 'done':
            for res in self:
                res.send_approval_done_notify()

        if state == 'refuse':
            for res in self:
                res.send_refuse_notify()
        if state == 'cancel':
            for res in self:
                res.send_cancel_notify()

        return result

    @api.model
    def approval_flow_instance_get(self, approval_flow_id, model_name, res_id):
        """模型方法：获取审批流实例

                :param model_name:      模型名称
                :param res_id:          记录ID

                :return instance:       审批流实例对象
                """
        instance = self.search(
            [('res_model', '=', model_name), ('res_id', '=', res_id), ('flow_id', '=', approval_flow_id)],
            limit=1, order='id desc')
        return instance

    @api.model
    def instance_get(self, model_name, res_id):
        """模型方法：获取审批流实例

        :param model_name:      模型名称
        :param res_id:          记录ID

        :return instance:       审批流实例对象
        """
        instance = self.search([('res_model', '=', model_name), ('res_id', '=', res_id)])
        return instance

    @api.depends('sequence', 'step_ids', 'step_ids.node_id')
    def _compute_all_node_ids(self):
        """计算所有节点"""
        for res in self:
            sequence = res.sequence
            node_ids = [step.node_id.id for step in res.step_ids.filtered(lambda x: x.sequence == sequence)]
            res.all_node_ids = json.dumps(node_ids)

    @api.depends('res_model')
    def _compute_model_name(self):
        model_obj = self.env['ir.model']
        for res in self:
            res.model_name = model_obj.search([('model', '=', res.res_model)]).name

    def _compute_current_step_ids(self):
        for res in self:
            res.current_step_ids = res.step_ids.filtered(lambda x: x.sequence == res.sequence)

    def cancel_approval(self):
        """取消审批"""
        if self.state != 'approvaling':
            raise ValidationError('The document is already %s, cannot cancel' % (dict(STATES)[self.state],))

        log_obj = self.env['web.approval.log']
        log_obj.create({
            'instance_id': self.id,
            'action': 'cancel',
            'employee_id': self.env.user.employee_id.id,
        })

        res_model = self.res_model
        obj = self.env[res_model].with_context(approval_access_rule_pass=1)
        res = obj.browse(self.res_id)

        self.state = 'cancel'
        action = self.flow_id.approval_cancel_auto_run
        if action:
            for action_one in action.split(','):
                method = getattr(res.sudo(), action_one)
                if not method:
                    _logger.warning('=====web_approval===== method %s not found on model %s!' % (action, res_model))
                else:
                    method()

        # self.env['web.approval.step'].search(
        #     [('instance_id', '=', self.id), ('sequence', '=', self.sequence)]).write({'state': 'cancel'})

    def _cron_auto_generate_approval_instance(self):
        """自动产生审批实例
            对于在指定条件下才进行审批，创建单据时并不会创建审批记录，只有当单据的某个字段值满足一定的条件，才创建审批记录
        """
        flow_obj = self.env['web.approval.flow']

        values = []
        for flow in flow_obj.search([('state', '=', 'using'), ('multi_stage_approval', '=', True)]):
            history = flow.history or []  # 确认时存在的记录IDS
            model_name = flow.model_name  # 关联模型
            field = flow.multi_stage_field_id  # 多阶段审批字段(ir.model.field)
            multi_stage_field_id = field.id
            multi_stage_value = flow.multi_stage_value  # 多阶段审批字段值
            exist_ids = self.search([
                ('res_model', '=', model_name),
                ('multi_stage_field_id', '=', multi_stage_field_id),
                ('multi_stage_value', '=', multi_stage_value)
            ]).mapped('res_id')  # 存在的审批记录
            exist_ids += history
            for res in self.env[model_name].search([('id', 'not in', exist_ids), (field.name, '=', multi_stage_value)]):
                flow = res.approval_get_flow()  # 在这个方法中判断了多阶段审批
                if not flow:
                    continue

                values.append({
                    'flow_id': flow.id,
                    'res_model': model_name,
                    'res_id': res.id,
                    'multi_stage_field_id': multi_stage_field_id,
                    'multi_stage_value': multi_stage_value
                })

        if values:
            self.create(values)

    def load_approval_status(self):
        """计算审批状态"""
        current_context_tz = pytz.timezone(self.env.context.get("tz", 'Asia/Shanghai'))

        def get_instance_label():
            if instance_state == 'approvaling':
                # 计算等待审批人员名单
                steps = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                         ('state', '=', 'active'), ('node_id.ttype', '=', 'step')])
                step_empl_ids = set(steps.mapped('employee_ids').ids)  # 应审成员
                log_empl_ids = set(log_obj.search([('step_id', 'in', steps.ids)]).mapped('employee_id').ids)  # 已审批成员
                empl_ids = step_empl_ids.difference(log_empl_ids)  # 待审批成员
                approval_wait_employees = '、'.join(employee_obj.browse(empl_ids).mapped('name'))
                # 服务节点计算
                steps = step_obj.search([
                    ('instance_id', '=', instance_id),
                    ('sequence', '=', sequence),
                    ('node_id.ttype', '=', 'service'),
                    ('state', '=', 'active')
                ])
                node_names = '，'.join(steps.mapped('node_id').mapped('name'))
                # 合并
                approval_wait_employees = '、'.join(filter(lambda x: x, [approval_wait_employees, node_names]))
                return _('Waiting for %(employees)s to approve', employees=approval_wait_employees)

            if instance_state == 'refuse':
                employee = log_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                           ('action', '=', 'refuse')]).employee_id
                return _('%s rejected', employee.name)

            if instance_state == 'cancel':
                return _('%s cancelled approval', record.create_uid.name)

            if instance_state == 'draft':
                return _('Waiting for %(user)s to submit approval', user=record.create_uid.name)

            if instance_state == 'done':
                return _('Approval completed')

            return dict(STATES)[instance_state]

        def condition_test(link):
            condition = link.condition
            if not condition:
                return True

            return res_id in model_obj.search(safe_eval(condition)).ids

        def get_layer_state(steps):
            if instance_state == 'done':
                return 'pass'

            states = steps.mapped('state')
            if all([state == 'pass' for state in states]):
                return 'pass'

            if 'refuse' in states:
                return 'refuse'

            if 'cancel' in steps:
                return 'cancel'

            if 'active' in states:
                if instance_state == 'cancel':
                    return 'cancel'
                return 'active'

            return 'draft'

        def format_date(dt: datetime.datetime):
            if not dt:
                return None
            return datetime.datetime.fromtimestamp(dt.timestamp(), tz=current_context_tz).strftime(DATETIME_FORMAT)

        def get_layers():
            if instance_state == 'draft':
                return []

            # 计算前置节点
            prev_node_ids = []  # 前置节点
            node = self.flow_id.node_ids.filtered(lambda x: x.ttype == 'start')
            prev_node_ids.append(node.id)
            target_nodes = node.out_link_ids.filtered(condition_test).mapped('target_node_id')
            while len(target_nodes) == 1:
                prev_node_ids.append(target_nodes.id)
                target_nodes = target_nodes.out_link_ids.filtered(condition_test).mapped('target_node_id')

            # 计算后置节点
            suffix_node_ids = []  # 后置节点
            if node_obj.browse(prev_node_ids[-1]).ttype != 'end':
                node = self.flow_id.node_ids.filtered(lambda x: x.ttype == 'end')
                suffix_node_ids.append(node.id)
                source_nodes = node.in_link_ids.filtered(condition_test).mapped('source_node_id')
                while len(source_nodes) == 1:
                    suffix_node_ids.insert(0, source_nodes.id)
                    source_nodes = source_nodes.in_link_ids.filtered(condition_test).mapped('source_node_id')

            exclude_node_ids = prev_node_ids + suffix_node_ids  # 排除的节点
            middle_node_ids = list(set(json.loads(self.all_node_ids)) - set(exclude_node_ids))

            layers = []
            for node_id in prev_node_ids:
                node = node_obj.browse(node_id)
                if node.ttype in ['start', 'end']:
                    continue

                step = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                        ('node_id', '=', node_id)])
                layers.append({
                    'id': step.id,
                    'state': get_layer_state(step),
                    'steps': [{
                        'id': step.id,
                        'name': node.name,
                        'ttype': node.ttype,
                        'employees': [{
                            'id': employee.id,
                            'name': employee.name,
                            'action': log_obj.search(
                                [('step_id', '=', step.id), ('employee_id', '=', employee.id)]).action
                        } for employee in step.employee_ids],
                        'state': step.state,
                        'active_date': format_date(step.active_date),
                        'pass_date': format_date(step.pass_date),
                    }],
                })

            if middle_node_ids:
                steps = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                         ('node_id', 'in', middle_node_ids)], order='layer asc, id asc')
                layers.append({
                    'id': steps[0].id,
                    'state': get_layer_state(steps),
                    'steps': [{
                        'id': step.id,
                        'name': step.node_id.name,
                        'ttype': step.node_id.ttype,
                        'employees': [{
                            'id': employee.id,
                            'name': employee.name,
                            'action': log_obj.search(
                                [('step_id', '=', step.id), ('employee_id', '=', employee.id)]).action
                        } for employee in step.employee_ids],
                        'state': step.state,
                        'active_date': format_date(step.active_date),
                        'pass_date': format_date(step.pass_date),
                    } for step in steps],
                })

            for node_id in suffix_node_ids:
                node = node_obj.browse(node_id)
                if node.ttype == 'end':
                    continue

                step = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                        ('node_id', '=', node_id)])
                layers.append({
                    'id': step.id,
                    'state': get_layer_state(step),
                    'steps': [{
                        'id': step.id,
                        'name': node.name,
                        'ttype': node.ttype,
                        'employees': [{
                            'id': employee.id,
                            'name': employee.name,
                            'action': log_obj.search(
                                [('step_id', '=', step.id), ('employee_id', '=', employee.id)]).action
                        } for employee in step.employee_ids],
                        'state': step.state,
                        'active_date': datetime.datetime.fromtimestamp(step.active_date.timestamp(),
                                                                       current_context_tz),
                        'pass_date': step.pass_date,
                    }],
                })

            return layers

        def get_logs():
            """计算审批日志"""
            logs = [{
                'id': log.id,
                'node_name': {'Start': _('Start'), 'End': _('End')}.get(log.node_id.name, log.node_id.name),
                'action_date': datetime.datetime.fromtimestamp(log.create_date.timestamp(), current_context_tz),
                'employee': log.employee_id.name,
                'action': log.action,

                'action_label': dict(APPROVAL_ACTIONS)[log.action],
                'proposal': log.proposal,
                'proposal_text': html2plaintext(log.proposal or ''),  # 清洗html标签后的内容
            } for log in self.log_ids if log.action in ['commit', 'accept', 'refuse'] and not log.is_repeat]

            return logs

        step_obj = self.env['web.approval.step']
        log_obj = self.env['web.approval.log']
        employee_obj = self.env['hr.employee']
        node_obj = self.env['web.approval.node']
        model_obj = self.env[self.res_model].with_context(approval_access_rule_pass=1)

        instance_id = self.id
        sequence = self.sequence
        instance_state = self.state
        res_id = self.res_id
        record = model_obj.browse(res_id)

        return {
            'approvalState': {
                'state': instance_state,
                'label': get_instance_label(),
            },
            'layers': get_layers(),
            'logs': get_logs()
        }

    @api.model
    def get_systray_approval(self):
        wait_obj = self.env['web.approval.wait']
        commit_obj = self.env['web.approval.commit']
        approvaled_obj = self.env['web.approval.approvaled']

        return {
            'waitApprovals': wait_obj.search_read(),
            'commitApprovals': commit_obj.search_read(),
            'approvaledApprovals': approvaled_obj.search_read(),
        }

    def send_approval_done_notify(self):
        """审批完成发送邮件"""
        for instance in self:
            if not instance.flow_id.mail_notify_done:
                continue
            instance._send_state_notify(
                subject=_('Approval Completed: %(doc)s', doc=instance._approval_doc_label()),
                body_html=instance._approval_state_body(_('has been approved / completed')),
            )

    def send_refuse_notify(self):
        """发送驳回通知"""
        for instance in self:
            if not instance.flow_id.mail_notify_refuse:
                continue
            instance._send_state_notify(
                subject=_('Approval Rejected: %(doc)s', doc=instance._approval_doc_label()),
                body_html=instance._approval_state_body(_('has been rejected')),
            )

    def send_cancel_notify(self):
        """发送取消通知"""
        for instance in self:
            if not instance.flow_id.mail_notify_cancel:
                continue
            instance._send_state_notify(
                subject=_('Approval Cancelled: %(doc)s', doc=instance._approval_doc_label()),
                body_html=instance._approval_state_body(_('has been cancelled')),
            )

    def _approval_doc_label(self):
        self.ensure_one()
        doc = self._get_approval_document()
        if doc:
            return doc.display_name
        return '%s,%s' % (self.res_model or '', self.res_id or '')

    def _get_approval_document(self):
        self.ensure_one()
        if not self.res_model or not self.res_id:
            return self.env[self.res_model] if self.res_model in self.env else False
        try:
            return self.env[self.res_model].browse(self.res_id).exists()
        except Exception:
            return False

    def _get_commit_partners(self):
        """提交人（优先 commit 日志员工的用户 partner）。"""
        self.ensure_one()
        partners = self.env['res.partner']
        commit_logs = self.log_ids.filtered(lambda l: l.action == 'commit').sorted('id')
        for log in commit_logs[:1]:
            user = log.employee_id.user_id
            if user and user.partner_id:
                partners |= user.partner_id
        if not partners and self.create_uid and self.create_uid.partner_id:
            partners |= self.create_uid.partner_id
        return partners

    def _approval_document_url(self):
        self.ensure_one()
        base = ''
        try:
            icp = self.env['ir.config_parameter'].sudo()
            if hasattr(icp, 'get_str'):
                base = icp.get_str('web.base.url') or ''
            else:
                self.env.cr.execute("SELECT value FROM ir_config_parameter WHERE key=%s LIMIT 1", ('web.base.url',))
                row = self.env.cr.fetchone()
                base = (row[0] if row else '') or ''
        except Exception:
            base = ''
        return '%s/web#id=%s&model=%s&view_type=form' % (base, self.res_id, self.res_model)

    def _format_approval_email_html(self, paragraphs):
        """组装审批邮件 HTML。必须返回 Markup，否则 message_post 会转义成可见标签。"""
        parts = []
        for paragraph in paragraphs:
            if not paragraph:
                continue
            if isinstance(paragraph, Markup):
                parts.append(Markup('<p>%s</p>') % paragraph)
            else:
                parts.append(Markup('<p>%s</p>') % escape(paragraph))
        return Markup('').join(parts)

    def _approval_open_document_link(self):
        self.ensure_one()
        return Markup('<a href="%s">%s</a>') % (
            escape(self._approval_document_url()),
            escape(_('Open Document')),
        )

    def _approval_state_body(self, result_text):
        self.ensure_one()
        flow_name = self.flow_id.name or ''
        doc_label = self._approval_doc_label()
        summary = Markup('<b>%s</b> / %s %s.') % (
            escape(flow_name),
            escape(doc_label),
            escape(result_text),
        )
        return self._format_approval_email_html([
            _('Hello,'),
            summary,
            self._approval_open_document_link(),
        ])

    def _approval_invite_body(self, node):
        """待审批邀请邮件正文。"""
        self.ensure_one()
        flow_name = self.flow_id.name or ''
        node_name = node.name or ''
        doc_label = self._approval_doc_label()
        title = Markup('<b>%s</b> / %s') % (escape(flow_name), escape(node_name))
        return self._format_approval_email_html([
            _('Hello,'),
            _('You have a document waiting for your approval.'),
            title,
            doc_label,
            self._approval_open_document_link(),
        ])

    def _send_state_notify(self, subject, body_html):
        self.ensure_one()
        partners = self._get_commit_partners()
        self._send_approval_email(subject, body_html, partners)

    def _send_approval_email(self, subject, body_html, partners):
        """发送审批相关邮件；只发给指定 partner，不通知单据关注者。

        历史用 message_post(mt_comment) 会把「待审批」广播给费用单全部
        follower（含提交人），造成提交人收到 Waiting for approval、无关人海量邮件。
        """
        self.ensure_one()
        partners = partners.filtered(lambda p: p.email)
        if not partners:
            _logger.info(
                'web_approval: skip mail %r for instance %s — no partner email',
                subject, self.id,
            )
            return False

        # message_post：str 会被转义成可见 <p> 标签；必须传 Markup
        if not isinstance(body_html, Markup):
            body_html = Markup(body_html)

        doc = self._get_approval_document()
        # Chatter 仅留痕迹（mt_note 不通知 follower）；真正发信走 mail.mail
        if doc and hasattr(doc, 'message_post'):
            try:
                doc.sudo().with_context(
                    mail_create_nosubscribe=True,
                    mail_notify_force_send=False,
                ).message_post(
                    body=body_html,
                    subject=subject,
                    message_type='comment',
                    subtype_xmlid='mail.mt_note',
                    partner_ids=[],
                )
            except Exception as exc:
                _logger.warning(
                    'web_approval: message_post(note) failed for %s,%s: %s',
                    self.res_model, self.res_id, exc,
                )

        # Odoo 19 mail.mail sends once per email_to AND once per recipient_ids
        # partner — never set both for the same address (duplicate SMTP mail).
        # Prefer recipient_ids when partners are known; else email_to alone.
        mail_vals = {
            'subject': subject,
            'body_html': body_html,
            'auto_delete': True,
            'model': self.res_model or False,
            'res_id': self.res_id or False,
        }
        if partners:
            mail_vals['recipient_ids'] = [(6, 0, partners.ids)]
        else:
            emails = ','.join(filter(None, partners.mapped('email')))
            if emails:
                mail_vals['email_to'] = emails
            else:
                return False
        mail = self.env['mail.mail'].sudo().create(mail_vals)
        mail.send()
        return True
