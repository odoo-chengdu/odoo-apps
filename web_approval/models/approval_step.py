# -*- coding: utf-8 -*-
import logging
import json

from odoo import _, fields, models
from odoo.tools.safe_eval import safe_eval

_logger = logging.getLogger(__name__)


class ApprovalInstanceStep(models.Model):
    _name = 'web.approval.step'
    _description = 'Approval Step'
    _order = 'instance_id desc, sequence desc, layer asc'

    instance_id = fields.Many2one('web.approval.instance', 'Approval Record', ondelete='cascade')
    node_id = fields.Many2one('web.approval.node', 'Approval Node', ondelete="cascade")
    res_model = fields.Char('Model', related="instance_id.res_model", store=1)
    allow_custom_employee = fields.Boolean('Allow Custom Approver', related='node_id.allow_custom_employee')
    out_condition = fields.Selection(related='node_id.out_condition', string='Outgoing Constraint')
    out_count = fields.Integer(related='node_id.out_count', string='Approval Pass Count')
    ttype = fields.Selection(related='node_id.ttype', string='Node Type')
    res_id = fields.Integer('Record ID', related="instance_id.res_id", store=1)
    name = fields.Char('Node', related="node_id.name", store=1)
    employee_ids = fields.Many2many('hr.employee', string='Approver')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('active', 'In Approval'),
        ('pass', 'Passed'),
        ('refuse', 'Rejected'),
        ('cancel', 'Cancelled')
    ], 'Status', default='draft')
    sequence = fields.Integer('Batch No.')
    layer = fields.Integer('Layer')
    active_date = fields.Datetime('Arrival Time')
    pass_date = fields.Datetime('Completion Time')

    def write(self, vals):
        """发送审批邀请"""
        log_obj = self.env['web.approval.log']

        state = vals.get('state')
        if state == 'active':
            vals['active_date'] = fields.Datetime.now()

        if state == 'pass':
            vals['pass_date'] = fields.Datetime.now()

        result = super().write(vals)

        if state == 'active':
            for step in self:
                instance = step.instance_id
                if not instance.flow_id.model_id.dont_repeat_approval:  # 重复审批
                    step.approval_invite(step.employee_ids)  # 审批邀请
                    continue

                for employee in step.employee_ids:
                    info = log_obj.search([
                        ('instance_id', '=', instance.id),
                        ('sequence', '=', instance.sequence),
                        ('employee_id', '=', employee.id),
                        ('action', '=', 'accept')
                    ], limit=1)
                    if not info:
                        step.approval_invite(employee)  # 审批邀请

        return result

    def active_next_step(self):
        """激活下一个步骤"""
        def do_action(action):
            """执行节点迁出或Incoming Action"""
            if action:
                for action_one in action.split(','):
                    method = getattr(res.sudo(), action_one, None)
                    if not method:
                        _logger.warning('=====web_approval===== method %s not found on model %s!' % (action, res_model))
                    else:
                        method()

        def get_step_approval_count(empls, step_id):
            """计算步骤审批通过数量"""
            return log_obj.search_count([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                         ('step_id', '=', step_id),
                                         ('employee_id', 'in', empls.ids), ('action', 'in', ['accept'])])

        def get_need_count(empls, condition, node, step_id):
            """计算需要审批人员数量"""
            count = len(empls) if condition == 'all' else node.out_count  # 需要审批的数量
            # 计算转签数量
            turn_to_count = log_obj.search_count([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                                  ('step_id', '=', step_id), ('action', 'in', ['turn_to'])])
            count -= turn_to_count

            return count

        def get_step_is_pass(step_c, node):
            """计算步骤是否通过，仅从审批了的数量和需要审批者数判断"""
            condition = node.out_condition  # 迁出条件
            approvaled_count = get_step_approval_count(step_c.employee_ids, step_c.id)  # 步骤已审批数量
            need_count = get_need_count(step_c.employee_ids, condition, node, step_c.id)  # 需要审批的数量
            return approvaled_count >= need_count

        def get_prev_nodes(cur_node):
            """获取前置节点"""
            prev_node_ids = []  # 前置节点ids
            source_nodes = cur_node.in_link_ids.filtered(lambda x: x.source_node_id.id in all_node_ids).mapped(
                'source_node_id')
            for source_node in source_nodes:
                link = link_obj.search([('source_node_id', '=', source_node.id), ('target_node_id', '=', cur_node.id)])
                if not link:
                    continue
                condition = link.condition
                if condition:
                    if res_id in model_obj.search(safe_eval(condition)).ids:
                        prev_node_ids.append(source_node.id)
                else:
                    prev_node_ids.append(source_node.id)

            return prev_node_ids

        def get_prev_step_pass(cur_node):
            """计算前置节点是否完成"""
            prev_node_ids = get_prev_nodes(cur_node)  # 前置节点ids

            # 前置步骤完成数量
            prev_step_pass_count = self.search_count([
                ('instance_id', '=', instance_id), ('sequence', '=', sequence),
                ('node_id', 'in', prev_node_ids), ('state', 'in', ['pass'])])
            # 前置步骤需要完成数量
            in_count = len(prev_node_ids) if cur_node.in_condition == 'all' else cur_node.in_count
            return prev_step_pass_count >= in_count

        def pass_prev_step(cur_node):
            """完成前置步骤"""
            prev_node_ids = get_prev_nodes(cur_node)  # 前置节点ids
            lines = self.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                 ('node_id', 'in', prev_node_ids), ('state', 'in', ['draft', 'active'])])
            if lines:
                lines.write({'state': 'pass'})

        def clear_proxy():
            """被代理审批，删除代理人审批；代理人审批，删除被代理人审批"""
            del_employee_ids = []
            proxy_record_ids = []
            # 被代理人审批(删除代理人)
            proxy_records = proxy_record_obj.search([('step_id', '=', self.id), ('employee_id', '=', cur_employee_id)])
            employee_ids = proxy_records.mapped('proxy_employee_id').ids
            del_employee_ids += [(3, employee_id) for employee_id in employee_ids]
            proxy_record_ids += proxy_records.ids

            # 代理人审批(删除被代理人)
            proxy_records = proxy_record_obj.search([('step_id', '=', self.id),
                                                     ('proxy_employee_id', '=', cur_employee_id)])
            employee_ids = proxy_records.mapped('employee_id').ids
            del_employee_ids += [(3, employee_id) for employee_id in employee_ids]
            proxy_record_ids += proxy_records.ids

            if del_employee_ids:
                self.employee_ids = del_employee_ids

            if proxy_record_ids:
                proxy_record_obj.browse(proxy_record_ids).unlink()

        def step_active_proxy(step_c):
            """步骤激活代理审批处理
                如果代理员工已审批通过，则代理无效，即不去修改步骤的审批人员
            """
            employee_ids = set(step_c.employee_ids.ids)  # 待审人员ID
            if dont_repeat_approval:
                approvaled_employee_ids = set(log_obj.search([
                    ('instance_id', '=', instance_id), ('sequence', '=', sequence),
                    ('action', 'in', ['accept', 'turn_to'])]).mapped('employee_id').ids)  # 已审批人员ID
                employee_ids -= approvaled_employee_ids

            employee_ids = list(employee_ids)
            if not employee_ids:
                return

            # 代理
            proxies = proxy_obj.search([
                ('flow_id', '=', flow_id),
                ('state', '=', 'valid'),
                ('employee_id', 'in', employee_ids)])

            add_employee_ids = []  # 代理员工
            values = []
            for proxy in proxies:
                employee_id = proxy.employee_id.id
                proxy_employee = proxy.proxy_employee_id
                proxy_employee_id = proxy_employee.id
                add_employee_ids.append((4, proxy_employee_id))
                values.append({
                    'step_id': step_c.id,
                    'proxy_id': proxy.id,
                    'employee_id': employee_id,
                    'proxy_employee_id': proxy_employee_id
                })
                # 发送邀请邮件
                self.approval_invite(proxy_employee)

            if add_employee_ids:
                step_c.employee_ids = add_employee_ids  # 把代理人员添加到审批人员中

            # 创建审批代理记录
            if values:
                proxy_record_obj.create(values)

        link_obj = self.env['web.approval.link']
        log_obj = self.env['web.approval.log']
        proxy_obj = self.env['web.approval.proxy'].sudo()  # 审批代理
        proxy_record_obj = self.env['web.approval.proxy.record']  # 审批代理记录

        instance = self.instance_id  # 审批实例
        instance_id = instance.id
        all_node_ids = json.loads(instance.all_node_ids)  # 审批实例所有节点(包括开始和结束节点)
        flow = instance.flow_id  # 审批流程
        flow_id = flow.id
        dont_repeat_approval = flow.model_id.dont_repeat_approval  # 不重复审批
        res_model = instance.res_model  # 关联模型
        model_obj = self.env[res_model].with_context(approval_access_rule_pass=1)
        res_id = instance.res_id
        res = model_obj.browse(res_id)  # 关联的单据
        cur_employee_id = self.env.user.employee_id.id

        current_node = self.node_id  # 当前节点
        sequence = self.sequence  # 批号

        current_step_pass = True  # 步骤是否完成

        # 当前步骤是否审批完成(验证源节点的out_condition(迁出条件))
        if current_node.ttype == 'step':  # 只有用户节点才验证迁出条件
            # 删除审批代理(此步须放在这里执行，否则会影响后面计算完成数量)
            clear_proxy()
            current_step_pass = get_step_is_pass(self, current_node)  # 步骤是否审批完成

        if current_step_pass:
            # 执行节点Outgoing Action(out_action)
            do_action(current_node.out_action)
            # 完成当前步骤
            self.state = 'pass'

        # 完成待审批和审批中的步骤(排除开始节点、结束节点和服务节点)
        if dont_repeat_approval:
            for step in self.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                     ('node_id.ttype', 'in', ['step']), ('state', 'in', ['active', 'draft'])],
                                    order='layer asc'):
                current_node = step.node_id  # 当前节点
                prev_step_pass = get_prev_step_pass(current_node)  # 前置步骤是否完成
                if not prev_step_pass:
                    continue

                step_pass = get_step_is_pass(step, current_node)  # 步骤是否审批完成
                if step_pass:  # 步骤是否审批完成
                    step.state = 'pass'
                    # 执行节点Outgoing Action
                    do_action(current_node.out_action)
                    # 完成前置步骤
                    pass_prev_step(current_node)

        # 激活其他步骤
        if dont_repeat_approval or current_step_pass:
            for step in self.search(
                    [('instance_id', '=', instance_id), ('sequence', '=', sequence), ('state', '=', 'draft')],
                    order='layer asc'):
                current_node = step.node_id
                prev_step_pass = get_prev_step_pass(current_node)  # 前置步骤是否完成
                if not prev_step_pass:
                    continue

                step.state = 'active'
                # 执行Incoming Action
                do_action(current_node.in_action)
                # 完成前置步骤
                pass_prev_step(current_node)
                # 代理审批处理
                if current_node.ttype == 'step':
                    step_active_proxy(step)

        # 完成整个审批流程
        if current_step_pass:
            step = self.search([('instance_id', '=', instance_id), ('sequence', '=', sequence), ('node_id.ttype', '=', 'end')])
            if step.state == 'active':
                step.state = 'pass'
                instance.state = 'done'
                # 审批完成时执行的动作
                do_action(flow.approval_auto_run)
                log_obj.create({
                    'instance_id': instance_id,
                    'step_id': step.id,
                    'employee_id': '',
                    'action': 'end',
                    'is_repeat': True
                })

    def _cron_approval_service_node(self):
        """自动审批服务节点，优先做方法处理"""
        for step in self.search([('instance_id.state', '=', 'approvaling'), ('state', '=', 'active'), ('node_id.ttype', '=', 'service')]):
            service_out_action = step.node_id.service_out_action
            res = self.env[step.res_model].browse(step.res_id)
            method = getattr(res, service_out_action, None)
            if method:
                if method():
                    step.active_next_step()

                continue

            if step.res_id in res.search(safe_eval(service_out_action)).ids:
                step.active_next_step()

    def approval_invite(self, employee):
        """审批邀请：节点开启「Email on Arrival」时，只向仍需审批的人发邮件。

        - 本轮已 accept 的人不再发（无需再操作）
        - 提交人永不收「Waiting for your approval」（完成/驳回通知另走 done/refuse）
        """
        self.ensure_one()
        node = self.node_id
        if not node or node.ttype != 'step' or not node.mail_notify_on_enter:
            return

        employees = employee if isinstance(employee, models.BaseModel) else self.env['hr.employee']
        if not employees:
            return

        instance = self.instance_id
        accepted_ids = set(self.env['web.approval.log'].search([
            ('instance_id', '=', instance.id),
            ('sequence', '=', instance.sequence),
            ('action', '=', 'accept'),
        ]).mapped('employee_id').ids)
        employees = employees.filtered(lambda e: e.id not in accepted_ids)
        if not employees:
            return

        partners = employees.mapped('user_id.partner_id').filtered(lambda p: p.email)
        # 提交人不是待办审批人：排除邀请
        partners -= instance._get_commit_partners()
        if not partners:
            _logger.info(
                'web_approval: skip invite mail for step %s — no actionable approver email',
                self.id,
            )
            return

        subject = _('Approval Pending: %(node)s / %(doc)s',
                    node=node.name or '',
                    doc=instance._approval_doc_label())
        body_html = instance._approval_invite_body(node)
        instance._send_approval_email(subject, body_html, partners)