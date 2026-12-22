# -*- coding: utf-8 -*-
import json
from collections import deque
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval

_logger = logging.getLogger(__name__)


def topo_sort(graph):
    """计算节点层次"""
    # 计算每个节点的入度
    indegrees = {node: 0 for node in graph}
    for node in graph:
        for neighbor in graph[node]:
            indegrees[neighbor] += 1

    # 将入度为0的节点加入到队列中
    queue = deque([node for node in graph if indegrees[node] == 0])
    layers = {node: 0 for node in queue}  # 初始化每个节点的层数为0

    # 依次处理队列中的节点，更新邻居节点层数和入度
    while queue:
        node = queue.popleft()
        for neighbor in graph[node]:
            indegrees[neighbor] -= 1
            if indegrees[neighbor] == 0:
                queue.append(neighbor)
                layers[neighbor] = layers[node] + 1

    # 如果图中存在环，则返回None
    if len(layers) != len(graph):
        return None

    return layers


class CommitWizard(models.TransientModel):
    _name = 'web.approval.commit.wizard'
    _description = 'Submit Approval Wizard'

    instance_id = fields.Many2one('web.approval.instance', string='Approval Instance')

    flow_id = fields.Many2one('web.approval.flow', string='Flow Name')
    flow_version = fields.Integer(related='flow_id.version', string='Flow Version')
    flow_ids = fields.Many2many(
        'web.approval.flow', 'commit_wizard_approval_flow_rel', string='Available Flows',
        compute='_compute_flow_ids',
    )
    res_id = fields.Integer(string='Document ID')
    res_model = fields.Char(string='Document Model')
    company_ids = fields.Many2many('res.company', string='Companies')
    line_ids = fields.One2many('web.approval.commit.wizard.line', 'wizard_id', string='Approval Lines')
    node_ids = fields.Char(
        string='All Node IDs',
        help='Structure: [node_id, node_id, ...]',
    )

    @api.model
    def default_get(self, fields_list):
        res = super(CommitWizard, self).default_get(fields_list)
        res['company_ids'] = [(6,0,self.env.companies.ids)]
        # 默认选中第一个可用的审批流
        if 'flow_id' in fields_list and not res.get('flow_id'):
            res_id = res.get('res_id') or self.env.context.get('default_res_id')
            res_model = res.get('res_model') or self.env.context.get('default_res_model')
            if res_id and res_model:
                flow = self._get_available_flow(res_id, res_model)
                if flow:
                    res['flow_id'] = flow.id
        return res

    def _get_available_flow(self, res_id, res_model):
        """按与单独提交向导相同的逻辑选择单据可用的审批流。

        批量提交也复用此方法，确保批量与单条提交的审批流选择完全一致：
        - state='using' 且未禁用（is_disabled=False）
        - 审批流公司必须包含当前用户公司
        - 有条件时，仅当单据满足条件才选中；否则选中第一个无条件流程
        """
        flows = self.env['web.approval.flow'].sudo().search(
            [('state', '=', 'using'), ('is_disabled', '=', False),
             ('model_name', '=', res_model), ('company_ids', 'in', self.env.companies.ids)])
        for flow in flows:
            if flow.condition:
                ids = self.env[res_model].sudo().search(safe_eval(flow.condition)).ids
                if res_id in ids:
                    return flow
            else:
                return flow
        return self.env['web.approval.flow']

    @api.model_create_multi
    def create(self, vals_list):
        return super(CommitWizard, self).create(vals_list)

    @api.depends('res_id','res_model')
    def _compute_flow_ids(self):
        for one in self:
            data = []
            if one.res_id and one.res_model:
                flows = self.env['web.approval.flow'].sudo().search(
                    [('state', '=', 'using'), ('is_disabled', '=', False), ('model_name', '=', one.res_model), ('company_ids','in', self.env.companies.ids)])
                for flow in flows:
                    if flow.condition:
                        condition = safe_eval(flow.condition)
                        res_ids = self.env[one.res_model].sudo().search(condition).ids
                        if one.res_id in res_ids:
                            data.append(flow.id)
                    else:
                        data.append(flow.id)
            one.flow_ids = [(6, 0, data)]

    def approval_create_flow(self, flow, res_id, res_model):
        """创建审批流程，与视图无关"""
        values = []
        vals = {
            'flow_id': flow.id,
            'res_model': res_model,
            'res_id': res_id,
        }
        if flow.multi_stage_approval:
            vals.update({
                'multi_stage_field_id': flow.multi_stage_field_id.id,
                'multi_stage_value': flow.multi_stage_value
            })
        values.append(vals)

        if values:
            res = self.env['web.approval.instance'].create(values)
            return res
        else:
            return None

    def _prepare_commit_lines_from_flow(self, flow, res_model, res_id):
        """根据流程与单据计算 node_ids 与向导行（不创建审批实例）。"""
        node_obj = self.env['web.approval.node']
        model_obj = self.env[res_model].sudo()
        model = model_obj.browse(res_id)
        paths = self._get_paths_from_flow(flow, res_model, res_id)
        if len(paths) != 1:
            raise ValidationError(_('Approval path is not unique or does not exist!'))
        node_ids = paths[0]
        line_ids = [(0, 0, {
            'node_id': node.id,
            'employee_ids': self._get_default_employee(node.id, model),
            'apply_document': False,
        }) for node in node_obj.search([('id', 'in', node_ids), ('ttype', 'in', ['step', 'service'])])]
        adj_list = {}
        for node in node_obj.browse(node_ids):
            target_node_ids = []
            for link in node.out_link_ids:
                if link.condition:
                    ids = model_obj.search(safe_eval(link.condition, {})).ids
                    if res_id in ids:
                        target_node_ids.append(link.target_node_id.id)
                else:
                    target_node_ids.append(link.target_node_id.id)
            adj_list[node.id] = target_node_ids

        layers = topo_sort(adj_list)
        if layers:
            new_line_ids = []
            for line in line_ids:
                if line[0] != 0:
                    continue
                layer = layers.get(line[2]['node_id'], 0)
                line[2]['layer'] = layer
                new_line_ids.append(line)
            new_line_ids.sort(key=lambda x: x[2]['layer'])
            line_ids = new_line_ids
        return json.dumps(node_ids), line_ids

    @api.onchange('flow_id')
    def onchange_flow(self):
        """仅预填审批人；确认前不创建审批实例，也不在此时将实例标为取消。"""
        if not self.flow_id:
            return {
                'value': {
                    'line_ids': [(5, 0, 0)],
                    'node_ids': False,
                }
            }
        res_id = self.res_id or self.env.context.get('res_id')
        res_model = self.res_model or self.env.context.get('res_model')
        if not res_id or not res_model:
            return {}
        node_ids_json, line_ids = self._prepare_commit_lines_from_flow(
            self.flow_id, res_model, res_id)
        return {
            'value': {
                'node_ids': node_ids_json,
                'line_ids': [(5, 0, 0)] + line_ids,
            }
        }

    # @api.onchange('instance_id')
    # def onchange_instance(self):
    #     """计算节点层次"""
    #     if self.instance_id:
    #         node_obj = self.env['web.approval.node']
    #         instance_obj = self.env['web.approval.instance']
    #         instance = self.instance_id
    #         paths = self._get_paths(instance.id)
    #         if len(paths) != 1:
    #             raise ValidationError('审批路么不唯一或不存在！')
    #         model_obj = self.env[instance.res_model]
    #         res_id = instance.res_id
    #         model = model_obj.browse(res_id)
    #         node_ids = paths[0]
    #         self.node_ids = json.dumps(node_ids)
    #         line_ids = [(0, 0, {
    #             'node_id': node.id,
    #             'employee_ids': self._get_default_employee(node.id, model),
    #             'apply_document': True if node.approval_type == 'field' else False,
    #         })for node in node_obj.search([('id', 'in', node_ids), ('ttype', 'in', ['step', 'service'])])]
    #         adj_list = {}
    #         for node in node_obj.browse(node_ids):
    #             target_node_ids = []
    #             for link in node.out_link_ids:
    #                 if link.condition:
    #                     ids = model_obj.search(safe_eval(link.condition, {})).ids
    #                     if res_id in ids:
    #                         target_node_ids.append(link.target_node_id.id)
    #                 else:
    #                     target_node_ids.append(link.target_node_id.id)
    #
    #             adj_list[node.id] = target_node_ids
    #
    #         layers = topo_sort(adj_list)
    #         if layers:
    #             new_line_ids = []
    #             for line in line_ids:
    #                 if line[0] != 0:
    #                     continue
    #
    #                 layer = layers.get(line[2]['node_id'], 0)
    #                 line[2]['layer'] = layer
    #                 line_ids.append(line)
    #
    #             line_ids.sort(key=lambda x: x[2]['layer'])
    #             line_ids  = new_line_ids
    #         self.line_ids = line_ids

    # def default_get(self, fields_list):
    #     """计算节点层次"""
    #     node_obj = self.env['web.approval.node']
    #     instance_obj = self.env['web.approval.instance']
    #
    #     result = super(CommitWizard, self).default_get(fields_list)
    #     if not result.get('instance_id'):
    #         return result
    #
    #     paths = self._get_paths(result['instance_id'])  # 数据结构：[[node_id, node_id, ...], ...]
    #     if len(paths) != 1:
    #         raise ValidationError('审批路么不唯一或不存在！')
    #
    #     instance = instance_obj.browse(result['instance_id'])
    #     model_obj = self.env[instance.res_model]
    #     res_id = instance.res_id
    #     model = model_obj.browse(res_id)
    #
    #     node_ids = paths[0]
    #     result.update({
    #         'node_ids': json.dumps(node_ids),
    #         'flow_id': instance.flow_id.id,
    #         'line_ids': [(0, 0, {
    #             'node_id': node.id,
    #             'employee_ids': self._get_default_employee(node.id, model),
    #             'apply_document': True if node.approval_type == 'field' else False,
    #         })for node in node_obj.search([('id', 'in', node_ids), ('ttype', 'in', ['step', 'service'])])]
    #     })
    #
    #     adj_list = {}
    #     for node in node_obj.browse(node_ids):
    #         target_node_ids = []
    #         for link in node.out_link_ids:
    #             if link.condition:
    #                 ids = model_obj.search(safe_eval(link.condition, {})).ids
    #                 if res_id in ids:
    #                     target_node_ids.append(link.target_node_id.id)
    #             else:
    #                 target_node_ids.append(link.target_node_id.id)
    #
    #         adj_list[node.id] = target_node_ids
    #
    #     layers = topo_sort(adj_list)
    #     if layers:
    #         line_ids = []
    #         for line in result['line_ids']:
    #             if line[0] != 0:
    #                 continue
    #
    #             layer = layers.get(line[2]['node_id'], 0)
    #             line[2]['layer'] = layer
    #             line_ids.append(line)
    #
    #         line_ids.sort(key=lambda x: x[2]['layer'])
    #         result['line_ids'] = line_ids
    #
    #     return result

    def btn_commit(self):
        """提交审批"""
        step_obj = self.env['web.approval.step']
        node_obj = self.env['web.approval.node']
        employee_obj = self.env['hr.employee']
        log_obj = self.env['web.approval.log']

        if not self.flow_id:
            raise ValidationError(_('Please select an approval flow.'))
        res_id = self.res_id or self.env.context.get('res_id')
        res_model = self.res_model or self.env.context.get('res_model')
        if not res_id or not res_model:
            raise ValidationError(_('Missing document information; cannot submit for approval.'))

        if not self.node_ids or not self.line_ids:
            raise ValidationError(_('Please select an approval flow to load nodes and approvers first.'))

        instance = self.instance_id
        existing = self.env['web.approval.instance'].search([
            ('res_model', '=', res_model),
            ('res_id', '=', res_id),
            ('state', 'in', ['approvaling']),
        ], order='id desc', limit=1)
        if existing and (not self.instance_id or self.instance_id.id != existing.id):
            raise ValidationError(_('This document already has an approval in progress. Please do not submit again.'))

        if not instance:
            instance = self.approval_create_flow(self.flow_id, res_id, res_model)
            if not instance:
                raise ValidationError(_('Unable to create approval instance.'))
        elif instance.flow_id != self.flow_id:
            raise ValidationError(_(
                'The current approval instance does not match the selected flow. '
                'Please close the wizard and submit again.'
            ))

        # 禁止重复拉交
        if instance.state not in ['draft', 'cancel', 'refuse']:
            return

        res = self.env[res_model].browse(res_id)
        create_uid = getattr(instance, 'create_uid').id
        employee_id = employee_obj.sudo().search([('user_id', '=', create_uid)], limit=1).id
        instance_id = instance.id

        # 1、修改审批状态
        sequence = instance.sequence + 1
        instance.write({
            'state': 'approvaling',  # 审批中
            'sequence': sequence,  # 批号
        })

        # 2、创建审批明细, 审批类型为指定字段，将审批人员回写到单据
        values = []
        max_layer = 0
        submitter_steps = []  # 提交人同时是审批人的步骤
        for line in self.line_ids:
            line_employee_ids = line.sudo().employee_ids
            if line.node_id.ttype == 'step' and not line_employee_ids:
                raise ValidationError(_('Please specify approvers for node: %s!', line.node_id.name))

            values.append({
                'instance_id': instance_id,
                'node_id': line.node_id.id,
                'employee_ids': [(6, 0, line_employee_ids.ids)],
                'sequence': sequence,  # 批号
                'layer': line.layer
            })
            if line.layer > max_layer:
                max_layer = line.layer

            # 记录提交人同时是审批人的步骤（后续自动审批通过）
            if employee_id and employee_id in line_employee_ids.ids:
                submitter_steps.append(line)

        node_ids = json.loads(self.node_ids)

        for node in node_obj.search([('id', 'in', node_ids), ('ttype', 'not in', ['step', 'service'])]):
            if node.ttype == 'start':
                start_emps = [(6, 0, [employee_id])] if employee_id else [(6, 0, [])]
                values.append({
                    'instance_id': instance_id,
                    'node_id': node.id,
                    'employee_ids': start_emps,
                    'sequence': sequence,  # 批号
                    'layer': 0,
                })
            elif node.ttype == 'end':
                values.append({
                    'instance_id': instance_id,
                    'node_id': node.id,
                    'sequence': sequence,  # 批号
                    'layer': max_layer + 1
                })

        step_obj.sudo().create(values)

        # 提交人同时是审批人时，自动审批通过
        for line in submitter_steps:
            step = step_obj.search([
                ('instance_id', '=', instance_id), ('sequence', '=', sequence),
                ('node_id', '=', line.node_id.id),
            ], limit=1)
            if step:
                log_obj.create({
                    'instance_id': instance_id,
                    'step_id': step.id,
                    'action': 'accept',
                    'employee_id': employee_id,
                })

        step = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                ('state', '=', 'draft'), ('node_id.ttype', '=', 'start')])
        # 3、创建审批信息(提交)
        log_obj.create({
            'instance_id': instance_id,
            'step_id': step.id,
            'action': 'commit',
            'employee_id': employee_id,
        })

        # 4、激活下一个审批节点
        step.active_next_step()

        # 5、提交时执行的动作
        action = self.flow_id.approval_before_run
        if action:
            for action_one in action.split(','):
                method = getattr(res.sudo(), action_one, None)
                if not method:
                    _logger.warning('=====web_approval===== method %s not found on model %s!' % (action, res_model))
                else:
                    method()

    def _get_default_employee(self, node_id, model):
        """计算默认的审批人员"""
        node_obj = self.env['web.approval.node']

        user = model.create_uid  # 单据创建者
        employee = user.sudo().employee_id

        result = []
        # sudo: ordinary users cannot read hr.employee on 19/20, approvers must still resolve
        node = node_obj.sudo().browse(node_id)
        node_name = node.name
        approval_type = node.approval_type  # 审批类型
        allow_custom_employee = node.allow_custom_employee  # 允许自定义审批者
        if approval_type == 'parent':  # 直属领导（支持多级）
            if not employee:
                raise ValidationError(_('The current user has no linked employee.'))

            level = node.parent_level or 1
            parent = employee
            for i in range(level):
                parent = parent.parent_id
                if not parent:
                    raise ValidationError(_(
                        'Level %(level)s manager not found for employee %(employee)s.',
                        level=i + 1, employee=employee.name,
                    ))
            result.append((4, parent.id))
        elif approval_type == 'department_head':  # 部门领导
            if not employee:
                raise ValidationError(_('The current user has no linked employee.'))

            department = employee.department_id
            if not department:
                raise ValidationError(_('The employee linked to the current user has no department.'))

            manager = department.manager_id
            if not manager:
                raise ValidationError(_('The department of the current user\'s employee has no manager.'))

            result.append((4, manager.id))
        elif approval_type == 'jobs':  # 岗位
            job = node.job_id
            emps = job.employee_ids
            if not emps and not allow_custom_employee:
                raise ValidationError(_(
                    'Approval node %(node)s: job %(job)s has no employees.',
                    node=node_name, job=job.name,
                ))

            for emp in emps:
                result.append((4, emp.id))
        elif approval_type == 'employees':  # 指定人员
            for emp in node.employee_ids:
                result.append((4, emp.id))
        elif approval_type == 'field':  # 指定字段（多字段合并）
            employees = node._get_employees_merged_from_document(model)
            if not employees and not allow_custom_employee:
                labels = [f.field_description or f.name for f in node.field_ids]
                field_labels = ', '.join(labels) if labels else _('None')
                raise ValidationError(_(
                    'Approval node %(node)s: no employees found on configured fields (%(fields)s).',
                    node=node_name, fields=field_labels,
                ))

            for emp in employees:
                result.append((4, emp.id))

        return result

    def _get_paths_from_flow(self, flow, res_model, res_id):
        """根据流程配置与单据解析审批路径（不依赖已存在的审批实例）。"""

        def search_graph(graph, start, end):
            """搜索树"""
            results = []
            generate_path(graph, [start], end, results)
            results.sort(key=lambda x: len(x))
            return results

        def generate_path(graph, path, end, results):
            """生成路径"""
            state = path[-1]
            if state == end:
                results.append(path)
            else:
                for arc in graph[state]:
                    if arc not in path:
                        generate_path(graph, path + [arc], end, results)

        graphs = {}
        for node in flow.node_ids:
            out_node_ids = [li.target_node_id.id for li in node.out_link_ids]
            graphs[node.id] = out_node_ids

        start_node_id = flow.node_ids.filtered(lambda x: x.ttype == 'start').id
        end_node_id = flow.node_ids.filtered(lambda x: x.ttype == 'end').id
        model_obj = self.env[res_model]

        paths = []
        all_paths = search_graph(graphs, start_node_id, end_node_id)

        for node_ids in all_paths:
            suffice = True
            for index in range(len(node_ids) - 1):
                source_node_id = node_ids[index]
                target_node_id = node_ids[index + 1]
                link = flow.link_ids.filtered(
                    lambda x, s=source_node_id, t=target_node_id: x.source_node_id.id == s and x.target_node_id.id == t
                )
                if link.condition:
                    ids = model_obj.search(safe_eval(link.condition, {})).ids
                    if res_id not in ids:
                        suffice = False
                        break

            if suffice:
                paths.append(node_ids)

        if len(paths) == 1:
            return paths

        path_groups = {}
        tail_node_ids = list(set([path[-2] for path in paths]))
        for node_id in tail_node_ids:
            path_groups.setdefault(node_id, [])
            for path in paths:
                if path[-2] == node_id:
                    path_groups[node_id].append(path)

        result = []
        for node_id in path_groups:
            ps = []
            for p in path_groups[node_id]:
                ps.extend(p)
            result.append(list(set(ps)))

        return result

    def _get_paths(self, instance_id):
        """获取审批路径（基于已存在的审批实例，兼容旧调用）。"""
        instance = self.env['web.approval.instance'].browse(instance_id)
        return self._get_paths_from_flow(instance.flow_id, instance.res_model, instance.res_id)

class CommitWizardLine(models.TransientModel):
    _name = 'web.approval.commit.wizard.line'
    _description = 'Submit Approval Wizard Line'
    _order = 'layer asc'

    wizard_id = fields.Many2one('web.approval.commit.wizard')
    node_id = fields.Many2one('web.approval.node', string='Node')
    allow_custom_employee = fields.Boolean(
        string='Allow Custom Approvers', related='node_id.allow_custom_employee',
    )
    ttype = fields.Selection(related='node_id.ttype', string='Node Type')
    approval_type = fields.Selection(related='node_id.approval_type', string='Approval Type')
    employee_ids = fields.Many2many('hr.employee', string='Approvers')
    layer = fields.Integer(string='Layer')
    apply_document = fields.Boolean(
        string='Apply to Document',
        help='For many2many fields, all approvers are written back; '
             'for many2one, only the first approver is written back.',
    )
