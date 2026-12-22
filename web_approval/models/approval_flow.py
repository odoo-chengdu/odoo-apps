# -*- coding: utf-8 -*-
import logging

from odoo import _, fields, models, api
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval
import types

_logger = logging.getLogger(__name__)

STATUS = {'using': [('readonly', True)], 'deprecated': [('readonly', True)]}


class ApprovalFlow(models.Model):
    _name = 'web.approval.flow'
    _description = 'Flow Configuration'

    _approval_field_translations = {
        'x_approval_status': {
            'en_US': 'Approval Status',
            'zh_CN': '审批状态',
        },
        'x_approval_state': {
            'en_US': 'Document Approval Status',
            'zh_CN': '单据审批状态',
        },
        'x_approval_instance_id': {
            'en_US': 'Approval Instance',
            'zh_CN': '审批实例',
        },
    }
    _approval_state_selection_translations = {
        'draft': {
            'en_US': 'To be submitted',
            'zh_CN': '待提交',
        },
        'approvaling': {
            'en_US': 'In approval',
            'zh_CN': '审批中',
        },
        'done': {
            'en_US': 'Done',
            'zh_CN': '完成',
        },
        'cancel': {
            'en_US': 'Cancelled',
            'zh_CN': '已取消',
        },
        'refuse': {
            'en_US': 'Rejected',
            'zh_CN': '已驳回',
        },
        'pause': {
            'en_US': 'Paused',
            'zh_CN': '已暂停',
        },
        'abort': {
            'en_US': 'Aborted',
            'zh_CN': '已中止',
        },
    }

    def get_node_ids_domain(self):
        """不展示开始工结束节点"""
        if 'only_show_step' in self.env.context:
            return [('ttype', 'in', ['step', 'service'])]

        return []

    @api.model
    def _parse_graph_field_ids(self, datas):
        """从流程图节点 data 解析 ir.model.fields 的 id 列表（兼容旧版单个 field_id）。"""
        raw = datas.get('field_ids')
        if raw:
            out = []
            for item in raw:
                if isinstance(item, (list, tuple)):
                    out.append(int(item[0]))
                else:
                    out.append(int(item))
            return out
        legacy = datas.get('field_id')
        if legacy and isinstance(legacy, (list, tuple)):
            return [int(legacy[0])]
        return []

    name = fields.Char('Name', required=True)

    model_id = fields.Many2one('web.approval.model', 'Approval Model', required=True, ondelete='cascade')
    model_name = fields.Char(string='Model Name', related='model_id.model_name', store=True)
    multi_stage_approval = fields.Boolean('Multi-stage Approval', related='model_id.multi_stage_approval', store=True)
    multi_stage_field_id = fields.Many2one('ir.model.fields', 'Multi-stage Approval Field',
                                           related='model_id.multi_stage_field_id', store=True)

    multi_stage_value = fields.Char('Multi-stage Approval Field Value')
    company_ids = fields.Many2many('res.company', string='Applicable Companies')
    condition = fields.Text('Condition')
    commit_action = fields.Char('Execute on Submit')
    cancel_action = fields.Char('Execute on Cancel')
    refuse_action = fields.Char('Execute on Reject')
    done_action = fields.Char('Execute on Complete')
    approval_cancel_auto_run = fields.Char(string='Auto-execute on Cancel Approval', help='Methods to auto-execute after the approval flow is cancelled, such as reviewing, confirming, etc., separated by commas')
    approval_can_run = fields.Char(string='Approval Button', help='Approval button')
    approval_cnt_run = fields.Char(string='Forbidden After Approval', help='Functions that cannot be executed after the approval flow is completed, such as modifying, deleting, etc., separated by commas')
    approval_auto_run = fields.Char(string='Auto-execute After Approval', help='Methods to auto-execute after the approval flow is completed, such as creating associated documents, etc., only one method name; note, must be a method without required parameters')
    approval_before_run = fields.Char(string='Auto-execute Before Submit', help='Methods to auto-execute before submitting the approval flow, such as creating associated documents, etc., only one method name; note, must be a method without required parameters')
    approval_before_cnt_run = fields.Char(string='Forbidden Before Submit', help='Methods forbidden before approval, such as creating associated documents, etc., only one method name; note, must be a method without required parameters')
    approval_refuse_auto_run = fields.Char(string='Auto-execute After Rejection', help='Methods to auto-execute after the approval flow is rejected, such as creating associated documents, etc., only one method name; note, must be a method without required parameters')
    approval_after_cnt_run = fields.Char(string='Forbidden During Approval', help='Cannot be executed during approval, such as modifying, deleting, etc., separated by commas')

    mail_notify_done = fields.Boolean(
        string='Email on Complete', default=True,
        help='Send email to the submitter when the approval flow is completed.')
    mail_notify_refuse = fields.Boolean(
        string='Email on Reject', default=True,
        help='Send email to the submitter when the approval flow is rejected.')
    mail_notify_cancel = fields.Boolean(
        string='Email on Cancel', default=True,
        help='Send email to the submitter when the approval flow is cancelled.')

    def action_draft(self):
        """
        重置为草稿
        """
        instance = self.env['web.approval.instance'].sudo().search(
            [('state', 'in', ['draft', 'approvaling']), ('flow_id', '=', self.id)])
        if instance:
            raise ValidationError(u"There are records with unfinished approval in the current approval flow, cannot reset to draft")
        else:
            self.state = 'draft'

    @api.constrains('approval_cancel_auto_run')
    def _constraints_approval_cancel_auto_run(self):
        for rec in self:
            if rec.approval_cancel_auto_run:
                rec._check_model_methods(rec.approval_cancel_auto_run)

    @api.constrains('approval_can_run')
    def _constraints_approval_can_run(self):
        for rec in self:
            if rec.approval_can_run:
                rec._check_model_methods(rec.approval_can_run)

    @api.constrains('approval_cnt_run')
    def _constraints_approval_cnt_run(self):
        for rec in self:
            if rec.approval_cnt_run:
                rec._check_model_methods(rec.approval_cnt_run)

    @api.constrains('approval_before_run')
    def _constraints_approval_before_run(self):
        for rec in self:
            if rec.approval_before_run:
                rec._check_model_methods(rec.approval_before_run)

    @api.constrains('approval_auto_run')
    def _constraints_approval_auto_run(self):
        for rec in self:
            if rec.approval_auto_run:
                rec._check_model_methods(rec.approval_auto_run)

    def _check_model_methods(self, methods):
        method_list = map(lambda x: x.strip(), methods.split(','))

        model = self.env[self.model_id.model_name]
        for f in method_list:
            if f and not hasattr(model, f) or not isinstance(getattr(model, f), types.MethodType):
                raise ValidationError(u"'%s' method does not exist: '%s'" % (self.model_id.model_name, f))

    @api.model
    def approval_flow_get(self, model_name, res_id=None):
        """获取审批流

        根据模型名称及记录ID，获取满足公司条件及记录条件的审批流程。

        :param model_name:      模型名称
        :param res_id:          记录ID

        :return flow:           审批流程对象
        """
        if res_id is None:
            return None

        model = self.env['ir.model'].sudo().search([('model', '=', model_name)])

        if model is False:
            raise ValidationError(f"Model '{model_name}' does not exist!")
        approval_model_id = self.env['web.approval.model'].sudo().search([('model_id', '=', model.id)]).id
        if approval_model_id is False:
            return None
        else:
            flows = self.search([('model_id', '=', approval_model_id)])
            _logger.debug(f'-->{flows}')

            if res_id and flows and isinstance(res_id, (int, float)):
                record = self.env[model_name].browse(res_id)
                if not record:
                    raise ValidationError(f"Model '{model_name}', record '{res_id}' does not exist!")

                # 记录存在公司属性，筛选满足公司条件的审批流程
                if hasattr(record, 'company_id'):
                    flows = flows.filtered(
                        lambda x: not x.company_ids or record.company_id.id in x.company_ids.ids)
                _logger.debug(f'-->{flows}')

                # 筛选满足条件的审批流程
                flows = flows.filtered(
                    lambda x: x.condition is False or record.id in self.env[model_name].sudo().search(
                        eval(x.condition)).ids)
                _logger.debug(f'-->{flows}')

                # 验证审批流程个数
                # if len(flows) > 1:
                #     raise ValidationError('适用于该记录的审批流程有多个，请检查审批流程配置！')

            _logger.debug(f'==>{flows}')
            return flows

    node_ids = fields.One2many('web.approval.node', 'flow_id', 'Nodes',
                               domain=get_node_ids_domain, copy=True)
    link_ids = fields.One2many('web.approval.link', 'flow_id', 'Node Transitions')

    active = fields.Boolean(default=True)
    version = fields.Integer('Version', default=1)
    state = fields.Selection([('draft', 'Draft'), ('using', 'In Use'), ('deprecated', 'Deprecated')],
                             default='draft', string='Status')
    is_disabled = fields.Boolean(string='Disabled', default=False)
    history = fields.Json('Record IDs Present at Confirmation', default=[],
                          help='During automatic approval record creation, if the record ID is in this list, no approval record will be automatically created')

    @api.onchange('model_id')
    def _onchange_model_id(self):
        """默认版本号，相同模型活动流程的版本号相同"""
        if self.model_id:
            model = self.model_id
            model_id = model.id
            vals = {'name': '%s Approval' % model.model_id.name}
            domain = [('model_id', '=', model_id), ('state', 'not in', ['deprecated'])]
            res = self.search(domain, limit=1)
            res and vals.update({'version': res.version, })
            if not res:
                flows = self.with_context(active_test=False).search([('model_id', '=', model_id)])
                vals.update({'version': max(flows.mapped('version')) + 1 if flows else 1})

            return {'value': vals}

    @api.onchange('model_id', 'multi_stage_field_id')
    def _onchange_multi_stage_field_id(self):
        """默认multi_stage_value字段值"""
        model_id = self.model_id.id
        multi_stage_field = self.multi_stage_field_id
        if model_id and multi_stage_field:
            selection = multi_stage_field.selection_ids.mapped('value')

            domain = [('model_id', '=', model_id), ('state', 'not in', ['deprecated']),
                      ('multi_stage_field_id', '=', multi_stage_field.id)]
            for sel in self.search(domain).mapped('multi_stage_value'):
                if sel in selection:
                    selection.remove(sel)
            if selection:
                return {'value': {'multi_stage_value': selection[0]}}

        return {'value': {'multi_stage_value': False}}

    @api.constrains('model_id', 'multi_stage_approval', 'multi_stage_field_id', 'multi_stage_value')
    def _check_multi_stage_approval(self):
        """验证多阶段审批字段值，对于不同公司，不同条件，强制验证"""
        for res in self:
            if not res.multi_stage_approval:
                continue

            # 验证multi_stage_value字段值是否在multi_stage_field_id字段的选项内
            multi_stage_field = res.multi_stage_field_id
            selection = multi_stage_field.selection_ids.mapped('value')
            multi_stage_value = res.multi_stage_value
            if multi_stage_value not in selection:
                raise ValidationError('Multi-stage approval field value must be one of %s' % (', '.join(selection),))

    @api.constrains('condition')
    def _check_condition(self):
        for flow in self:
            condition = flow.condition
            if not condition:
                continue

            try:
                condition = safe_eval(condition)
            except ValueError:
                raise ValidationError('Error parsing condition')

            try:
                self.env[flow.model_name].search(condition)
            except (ValueError, AssertionError):
                raise ValidationError('Field name contains errors')

        return True

    @api.model
    def _approval_field_xmlid(self, model_name, field_name):
        return 'web_approval.field_%s__%s' % (model_name.replace('.', '_'), field_name)

    @api.model
    def _approval_selection_xmlid(self, model_name, field_name, value):
        value = value.replace('.', '_').replace(' ', '_').lower()
        return 'web_approval.selection__%s__%s__%s' % (model_name.replace('.', '_'), field_name, value)

    def _filter_active_lang_translations(self, translations):
        """Only keep languages that are installed, so EN-only DBs can confirm flows."""
        if not translations:
            return translations
        active = set(self.env['res.lang'].sudo().search([]).mapped('code'))
        return {code: value for code, value in translations.items() if code in active}

    def _sync_approval_field_translations(self, field):
        """为动态安装到业务模型上的审批字段补齐 XMLID 与翻译。"""
        if not field:
            return

        field = field.sudo()
        translations = self._filter_active_lang_translations(
            self._approval_field_translations.get(field.name)
        )
        if translations:
            field.update_field_translations('field_description', translations)

        data_list = [{
            'xml_id': self._approval_field_xmlid(field.model, field.name),
            'record': field,
        }]
        if field.name == 'x_approval_state':
            for selection in field.selection_ids:
                selection_translations = self._filter_active_lang_translations(
                    self._approval_state_selection_translations.get(selection.value)
                )
                if selection_translations:
                    selection.sudo().update_field_translations('name', selection_translations)
                data_list.append({
                    'xml_id': self._approval_selection_xmlid(field.model, field.name, selection.value),
                    'record': selection,
                })
        self.env['ir.model.data'].sudo()._update_xmlids(data_list, update=True)

    def action_sync_approval_field_translations(self):
        """手动补齐当前审批模型已安装审批字段的翻译。"""
        fields_obj = self.env['ir.model.fields'].sudo()
        synced = 0
        for flow in self:
            if not flow.model_id or not flow.model_id.model_id:
                continue
            approval_fields = fields_obj.search([
                ('model_id', '=', flow.model_id.model_id.id),
                ('name', 'in', list(flow._approval_field_translations)),
            ])
            for field in approval_fields:
                flow._sync_approval_field_translations(field)
            synced += len(approval_fields)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Translation Supplement Complete',
                'message': 'Supplemented translations for %s approval fields.' % synced,
                'type': 'success' if synced else 'warning',
                'sticky': False,
            },
        }

    @api.constrains('cancel_action', 'refuse_action', 'done_action', 'commit_action')
    def _check_action(self):
        """校验取消时执行的方法和驳回时执行的方法"""
        for res in self:
            model_obj = self.env[res.model_name]
            cancel_action = res.cancel_action
            refuse_action = res.refuse_action
            done_action = res.done_action
            commit_action = res.commit_action
            if cancel_action and not getattr(model_obj, cancel_action, None):
                raise ValidationError('Execute on Cancel method: %s does not exist' % cancel_action)

            if refuse_action and not getattr(model_obj, refuse_action, None):
                raise ValidationError('Execute on Reject method: %s does not exist' % refuse_action)

            if done_action and not getattr(model_obj, done_action, None):
                raise ValidationError('Execute on Complete method: %s does not exist' % done_action)

            if commit_action and not getattr(model_obj, commit_action, None):
                raise ValidationError('Execute on Submit method: %s does not exist' % commit_action)

    def action_confirm(self):
        """确认，安装字段"""
        model_obj = self.env[self.model_name]
        fields_obj = self.env['ir.model.fields']

        history = model_obj.search([]).ids
        self.write({
            'state': 'using',
            'history': history
        })
        model_id = self.model_id.model_id.id
        approval_status_field = fields_obj.search([('model_id', '=', model_id), ('name', '=', 'x_approval_status')])
        if not approval_status_field:
            approval_status_field = fields_obj.sudo().create({
                'name': 'x_approval_status',
                'state': 'manual',
                'field_description': 'Approval Status',
                'model_id': model_id,
                'ttype': 'json',
                'readonly': True,
                'required': False,
                'store': False,
                'index': False,
                'copied': False,
                'depends': False,
                'compute': '_compute_approval_status',
                'groups': [[6, 0, []]],
                'related': False
            })
        self._sync_approval_field_translations(approval_status_field)

        approval_state_field = fields_obj.search([('model_id', '=', model_id), ('name', '=', 'x_approval_state')])
        if not approval_state_field:
            selection_ids = [
                (0, 0, {'value': 'draft', 'name': 'To be submitted'}), (0, 0, {'value': 'approvaling', 'name': 'In approval'}),
                (0, 0, {'value': 'done', 'name': 'Done'}), (0, 0, {'value': 'cancel', 'name': 'Cancelled'}),
                (0, 0, {'value': 'refuse', 'name': 'Rejected'}), (0, 0, {'value': 'pause', 'name': 'Paused'}),
                (0, 0, {'value': 'abort', 'name': 'Aborted'})
            ]
            approval_state_field = fields_obj.sudo().create({
                'name': 'x_approval_state',
                'state': 'manual',
                'field_description': 'Document Approval Status',
                'model_id': model_id,
                'ttype': 'selection',
                'readonly': True,
                'required': False,
                'store': False,
                'index': False,
                'copied': False,
                'depends': False,
                'compute': '_compute_approval_info',
                'groups': [[6, 0, []]],
                'related': False,
                'selection_ids': selection_ids
            })
        self._sync_approval_field_translations(approval_state_field)

        approval_instance_field = fields_obj.search([('model_id', '=', model_id), ('name', '=', 'x_approval_instance_id')])
        if not approval_instance_field:
            approval_instance_field = fields_obj.sudo().create({
                'name': 'x_approval_instance_id',
                'state': 'manual',
                'field_description': 'Approval Instance',
                'model_id': model_id,
                'relation': 'web.approval.instance',
                'ttype': 'many2one',
                'readonly': True,
                'required': False,
                'store': False,
                'index': False,
                'copied': False,
                'depends': False,
                'compute': '_compute_approval_info',
                'groups': [[6, 0, []]],
                'related': False
            })
        self._sync_approval_field_translations(approval_instance_field)

        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def action_deprecated(self):
        """废弃"""
        instance = self.env['web.approval.instance'].sudo().search(
            [('state', 'in', ['draft', 'approvaling']), ('flow_id', '=', self.id)])
        if instance:
            raise ValidationError(u"%s current approval flow has records with unfinished approval, cannot be deprecated" % (str(instance.mapped('res_id'))))
        else:
            self.state = 'deprecated'

    def action_disable(self):
        """停用审批流"""
        self.ensure_one()
        self.is_disabled = True

    def action_enable(self):
        """取消停用审批流"""
        self.ensure_one()
        self.is_disabled = False

    @api.model_create_multi
    def create(self, vals_list):
        # 自动添加开始和结束节点
        # 2026-12-20: 开始/结束节点不再通过 node_ids 命令创建。流程配置动作带 only_show_step 上下文时，
        # node_ids 的 domain 为 ttype in (step, service)，Odoo 20 会校验 one2many 链接，
        # 通过 node_ids 链接开始/结束节点会报 Cannot link inaccessible records。
        # 改为先创建流程，再直接创建开始/结束节点并写入 flow_id。
        pending = []
        for vals in vals_list:
            node_ids = list(vals.pop('node_ids', []) or [])
            start_vals = {
                'name': 'Start',
                'ttype': 'start',
                'allow_custom_employee': False,
                'allow_turn_to': False,
                'allow_increase': False,
                'approval_type': False,
                'in_condition': False,
                'out_condition': False,
                'position_x': -600,
                'position_y': 0
            }
            end_vals = {
                'name': 'End',
                'ttype': 'end',
                'allow_custom_employee': False,
                'allow_turn_to': False,
                'allow_increase': False,
                'approval_type': False,
                'in_condition': 'all',  # 这里一定是all
                'out_condition': False,
                'position_x': 600,
                'position_y': 0
            }
            pending.append((start_vals, end_vals))
            if node_ids:
                vals['node_ids'] = node_ids

        flows = super(ApprovalFlow, self).create(vals_list)
        node_vals = []
        for flow, (start_vals, end_vals) in zip(flows, pending):
            node_vals.append(dict(start_vals, flow_id=flow.id))
            node_vals.append(dict(end_vals, flow_id=flow.id))
        if node_vals:
            self.env['web.approval.node'].create(node_vals)
        flows.invalidate_recordset(['node_ids'])
        return flows

    def get_graph_data(self):
        """获取流程图数据"""

        def get_shape(node):
            if node.ttype == 'start':
                return 'start_event'
            if node.ttype == 'end':
                return 'end_event'
            return 'activity'

        # 节点
        nodes = [{
            'id': node.graph_id,
            'shape': get_shape(node),
            'width': node.size_width,
            'height': node.size_height,
            'position': {
                'x': node.position_x,
                'y': node.position_y
            },
            'label': {'Start': _('Start'), 'End': _('End')}.get(node.name, node.name),
            'data': {
                'id': node.id,
                'name': node.name,
                # 'ttype': node.ttype,
                'ttype_copy': node.ttype_copy,
                'allow_custom_employee': node.allow_custom_employee,  # 允许自定义审批者
                'allow_turn_to': node.allow_turn_to,  # 允许转签
                'allow_increase': node.allow_increase,  # 允许加签
                'mail_notify_on_enter': node.mail_notify_on_enter,  # 到达节点发邮件
                'approval_type': node.approval_type,  # 审批类型
                'job_id': [node.job_id.id, node.job_id.name] if node.job_id else False,  # 审批岗位
                'employee_ids': node.employee_ids.ids,  # 审批人员
                'field_ids': [[f.id, f.field_description or f.name] for f in node.field_ids],
                'out_condition': node.out_condition,  # 迁出约束
                'out_count': node.out_count,  # 审批通过数
                'in_condition': node.in_condition,  # 迁入约束
                'in_count': node.in_count,  # 前置节点审批通过数
                'in_action': node.in_action,  # Incoming Action
                'out_action': node.out_action,  # Outgoing Action
                'service_out_action': node.service_out_action,  # 迁出条件或动作
                'form_view_id': [node.form_view_id.id, node.form_view_id.name] if node.form_view_id else False,
            }
        } for node in self.node_ids]
        # 默认开始和结束结点
        if not list(filter(lambda x: x['shape'] == 'start_event', nodes)):
            nodes.append({
                'shape': 'start_event',
                'width': 50,
                'height': 50,
                'position': {
                    'x': 100,
                    'y': 100
                },
                'label': _('Start'),
            })
        if not list(filter(lambda x: x['shape'] == 'end_event', nodes)):
            nodes.append({
                'shape': 'end_event',
                'width': 50,
                'height': 50,
                'position': {
                    'x': 500,
                    'y': 100
                },
                'label': _('End'),
            })
        # 边
        edges = []
        for edge in self.link_ids:
            data = {
                'id': edge.graph_id,
                'shape': 'bpmn-edge',
                'source': {'cell': edge.source_node_id.graph_id, 'port': edge.source_port},
                'target': {'cell': edge.target_node_id.graph_id, 'port': edge.target_port},
                'data': {
                    'id': edge.id,
                    'condition': edge.condition  # 条件
                }
            }
            if edge.condition:
                data['labels'] = [{
                    'markup': [
                        {
                            'tagName': 'rect',
                            'selector': 'labelBody',
                        },
                        {
                            'tagName': 'text',
                            'selector': 'labelText',
                        }
                    ],
                    'attrs': {
                        'labelText': {
                            'text': 'Condition',
                            'fontSize': '10px',
                            'fill': '#ffa940',
                            'textAnchor': 'middle',
                            'textVerticalAnchor': 'middle',
                        },
                        'labelBody': {
                            'ref': 'labelText',
                            'refX': -5,
                            'refY': -4,
                            'refWidth': '100%',
                            'refHeight': '100%',
                            'refWidth2': 10,
                            'refHeight2': 8,
                            'stroke': '#ffa940',
                            'fill': '#fff',
                            'strokeWidth': 1,
                            'rx': 5,
                            'ry': 5
                        }
                    },
                    'position': {
                        'distance': 0.8,
                        'args': {
                            'keepGradient': True,
                            'ensureLegibility': True
                        }
                    }
                }]

            edges.append(data)

        result = []
        result.extend(nodes)
        result.extend(edges)
        return {
            'node_form_view_id': self.env.ref('web_approval.view_web_approval_node_form_diagram').id,
            'link_form_view_id': self.env.ref('web_approval.view_web_approval_link_form_diagram').id,
            'nodes': result
        }

    def save_graph_data(self, cells):
        """保存图形数据"""
        node_obj = self.env['web.approval.node']
        link_obj = self.env['web.approval.link']

        # 节点
        vals = []
        node_graph_ids = []
        nodes = list(filter(lambda x: x['shape'] in ['start_event', 'end_event', 'activity'], cells))
        for cell in nodes:
            graph_id = cell['id']
            shape = cell['shape']
            position_x = cell['position']['x']
            position_y = cell['position']['y']
            size_width = cell['size']['width']
            size_height = cell['size']['height']
            datas = cell.get('data', {})

            node_graph_ids.append(graph_id)

            node = node_obj.search([('flow_id', '=', self.id), ('graph_id', '=', graph_id)])
            # 新建节点
            if not node:
                # 开始或结束节点
                if shape in ['start_event', 'end_event']:
                    vals.append({
                        'flow_id': self.id,
                        'name': 'Start' if shape == 'start_event' else 'End',
                        'ttype': 'start' if shape == 'start_event' else 'end',
                        'position_x': position_x,
                        'position_y': position_y,
                        'size_width': size_width,
                        'size_height': size_height,
                        'graph_id': graph_id,
                    })
                # 中间节点
                else:
                    ttype_copy = datas['ttype_copy']
                    if ttype_copy == 'step':
                        approval_type = datas.get('approval_type')
                        job_id = False
                        employee_ids = False
                        field_ids_cmd = [(6, 0, [])]
                        if approval_type == 'jobs':
                            job_id = datas.get('job_id')
                            if job_id:
                                job_id = job_id[0]
                        elif approval_type == 'employees':
                            employee_ids = datas.get('employee_ids')
                        elif approval_type == 'field':
                            field_ids_cmd = [(6, 0, self._parse_graph_field_ids(datas))]

                        vals.append({
                            'flow_id': self.id,
                            'name': datas['name'],
                            'ttype': ttype_copy,
                            'ttype_copy': ttype_copy,

                            'allow_custom_employee': datas['allow_custom_employee'],
                            'allow_turn_to': datas['allow_turn_to'],
                            'allow_increase': datas['allow_increase'],
                            'mail_notify_on_enter': datas.get('mail_notify_on_enter', False),
                            'approval_type': datas.get('approval_type'),
                            'job_id': job_id,
                            'employee_ids': employee_ids,
                            'field_ids': field_ids_cmd,

                            'out_condition': datas['out_condition'],
                            'out_count': datas.get('out_count'),
                            'in_condition': datas['in_condition'],
                            'in_count': datas.get('in_count'),
                            'in_action': datas.get('in_action'),
                            'out_action': datas.get('out_action'),
                            'form_view_id': datas.get('form_view_id'),

                            'position_x': position_x,
                            'position_y': position_y,
                            'size_width': size_width,
                            'size_height': size_height,
                            'graph_id': graph_id,
                        })
                    else:
                        vals.append({
                            'flow_id': self.id,
                            'name': datas['name'],
                            'ttype': ttype_copy,
                            'ttype_copy': ttype_copy,

                            'service_out_action': datas.get('service_out_action'),
                            'in_action': datas.get('in_action'),
                            'out_action': datas.get('out_action'),

                            'position_x': position_x,
                            'position_y': position_y,
                            'size_width': size_width,
                            'size_height': size_height,
                            'graph_id': graph_id,
                        })
            # 修改节点
            else:
                if shape in ['start_event', 'end_event']:
                    node.write({
                        'position_x': position_x,
                        'position_y': position_y,
                        'size_width': size_width,
                        'size_height': size_height,
                    })
                else:
                    ttype_copy = datas['ttype_copy']
                    if ttype_copy == 'step':
                        approval_type = datas.get('approval_type')
                        job_id = False
                        employee_ids = False
                        field_ids_cmd = [(6, 0, [])]
                        if approval_type == 'jobs':
                            job_id = datas.get('job_id')
                            if job_id:
                                job_id = job_id[0]
                        elif approval_type == 'employees':
                            employee_ids = datas.get('employee_ids')
                        elif approval_type == 'field':
                            field_ids_cmd = [(6, 0, self._parse_graph_field_ids(datas))]

                        node.write({
                            'name': datas['name'],
                            'ttype': ttype_copy,
                            'ttype_copy': ttype_copy,

                            'allow_custom_employee': datas['allow_custom_employee'],
                            'allow_turn_to': datas['allow_turn_to'],
                            'allow_increase': datas['allow_increase'],
                            'mail_notify_on_enter': datas.get('mail_notify_on_enter', False),
                            'approval_type': datas.get('approval_type'),
                            'job_id': job_id,
                            'employee_ids': employee_ids,
                            'field_ids': field_ids_cmd,

                            'out_condition': datas['out_condition'],
                            'out_count': datas.get('out_count'),
                            'in_condition': datas['in_condition'],
                            'in_count': datas.get('in_count'),
                            'in_action': datas.get('in_action'),
                            'out_action': datas.get('out_action'),
                            'form_view_id': datas.get('form_view_id'),

                            'position_x': position_x,
                            'position_y': position_y,
                            'size_width': size_width,
                            'size_height': size_height,
                        })
                    else:
                        node.write({
                            'name': datas['name'],
                            'ttype': ttype_copy,
                            'ttype_copy': ttype_copy,

                            'service_out_action': datas.get('service_out_action'),
                            'in_action': datas.get('in_action'),
                            'out_action': datas.get('out_action'),

                            'position_x': position_x,
                            'position_y': position_y,
                            'size_width': size_width,
                            'size_height': size_height,
                        })

        nodes = None
        if vals:
            nodes = node_obj.create(vals)

        # 连接
        vals = []
        link_graph_ids = []
        links = list(filter(lambda x: x['shape'] in ['edge', 'bpmn-edge'], cells))
        for cell in links:
            graph_id = cell['id']
            source = cell['source']
            target = cell['target']
            datas = cell.get('data', {})

            link_graph_ids.append(graph_id)

            link = link_obj.search([('flow_id', '=', self.id), ('graph_id', '=', graph_id)])
            if not link:
                vals.append({
                    'flow_id': self.id,
                    'source_node_id': node_obj.search(
                        [('flow_id', '=', self.id), ('graph_id', '=', source['cell'])]).id,
                    'target_node_id': node_obj.search(
                        [('flow_id', '=', self.id), ('graph_id', '=', target['cell'])]).id,
                    'condition': datas.get('condition'),
                    'source_port': source['port'],
                    'target_port': target['port'],
                    'graph_id': graph_id
                })
            else:
                link.write({
                    'condition': datas.get('condition'),
                })
        if vals:
            link_obj.create(vals)

        # 删除
        self.node_ids.filtered(lambda x: x.graph_id not in node_graph_ids).unlink()
        self.link_ids.filtered(lambda x: x.graph_id not in link_graph_ids).unlink()

        result = []
        if nodes:
            result = [{'id': node.graph_id, 'label': {'Start': _('Start'), 'End': _('End')}.get(node.name, node.name)} for node in nodes]

        return result
