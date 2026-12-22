# -*- coding: utf-8 -*-
import logging
from lxml import etree

from odoo import models, api, _
from odoo.tools.safe_eval import safe_eval
import functools

from .approval_instance import STATES

_logger = logging.getLogger(__name__)


# def approval_exclude_model(method):
#     """排除model: 临时模型、AbstractModel类的模型、以web.approval.或ir.开头的模型"""
#
#     @functools.wraps(method)
#     def wrapper(self, *args, **kwargs):
#         if self.is_transient() or not self._auto or self._name.startswith('web.approval.') or self._name.startswith(
#                 'ir.'):
#             return
#
#         if 'exclude_approval' in self.env.context:
#             return
#
#         return method(self, *args, **kwargs)
#
#     return wrapper


class Base(models.AbstractModel):
    _inherit = 'base'

    # #################################################
    # 重写方法
    # #################################################
    @api.model_create_multi
    def create(self, vals_list):
        """记录创建时，创建关联的审批记录"""
        res = super().create(vals_list)
        # res.approval_create_flow()
        return res

    def unlink(self):
        """删除记录时，同时删除关联的审批记录"""
        self._approval_unlink_flow()
        return super().unlink()

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options)
        self._approval_ensure_fields()
        self._approval_strip_orphan_approval_fields_in_get_views(result)
        self._approval_patch_views(result)
        self._approval_ensure_models_fields_in_get_views(result)
        return result

    _APPROVAL_STRIP_FIELD_NAMES = ('x_approval_status', 'x_approval_state', 'x_approval_instance_id')

    @api.model
    def _approval_ensure_fields(self):
        """确保审批手动字段存在（模块升级后 uninstall_hook 会删除这些字段，需自动重建）。

        当模型有 using 状态的审批流但 x_approval_status 等手动字段缺失时，
        自动重新创建字段，无需人工干预。
        """
        if 'x_approval_status' in self._fields:
            return
        if not self._approval_model_has_using_flow():
            return

        model_id = self.env['ir.model'].sudo().search([('model', '=', self._name)], limit=1)
        if not model_id:
            return

        fields_obj = self.env['ir.model.fields'].sudo()
        flow_obj = self.env['web.approval.flow']

        # x_approval_status (JSON 计算字段)
        if not fields_obj.search_count([('model_id', '=', model_id.id), ('name', '=', 'x_approval_status')]):
            approval_status_field = fields_obj.create({
                'name': 'x_approval_status',
                'state': 'manual',
                'field_description': 'Approval Status',
                'model_id': model_id.id,
                'ttype': 'json',
                'readonly': True,
                'required': False,
                'store': False,
                'index': False,
                'copied': False,
                'depends': False,
                'compute': '_compute_approval_status',
                'groups': [[6, 0, []]],
                'related': False,
            })
            flow_obj._sync_approval_field_translations(approval_status_field)

        # x_approval_state (Selection 计算字段)
        if not fields_obj.search_count([('model_id', '=', model_id.id), ('name', '=', 'x_approval_state')]):
            selection_ids = [
                (0, 0, {'value': 'draft', 'name': 'To be submitted'}),
                (0, 0, {'value': 'approvaling', 'name': 'In approval'}),
                (0, 0, {'value': 'done', 'name': 'Done'}),
                (0, 0, {'value': 'cancel', 'name': 'Cancelled'}),
                (0, 0, {'value': 'refuse', 'name': 'Rejected'}),
                (0, 0, {'value': 'pause', 'name': 'Paused'}),
                (0, 0, {'value': 'abort', 'name': 'Aborted'}),
            ]
            approval_state_field = fields_obj.create({
                'name': 'x_approval_state',
                'state': 'manual',
                'field_description': 'Document Approval Status',
                'model_id': model_id.id,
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
                'selection_ids': selection_ids,
            })
            flow_obj._sync_approval_field_translations(approval_state_field)

        # x_approval_instance_id (Many2one 计算字段)
        if not fields_obj.search_count([('model_id', '=', model_id.id), ('name', '=', 'x_approval_instance_id')]):
            approval_instance_field = fields_obj.create({
                'name': 'x_approval_instance_id',
                'state': 'manual',
                'field_description': 'Approval Instance',
                'model_id': model_id.id,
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
                'related': False,
            })
            flow_obj._sync_approval_field_translations(approval_instance_field)

        # 刷新模型 registry，让新字段立即可用
        self.env.registry.clear_cache()

    @api.model
    def _approval_strip_orphan_field_nodes(self, root):
        """从 arch 根节点移除本模型已不存在的审批手动字段，避免 OWL 报错。会修改 root。"""
        changed = False
        for fname in self._APPROVAL_STRIP_FIELD_NAMES:
            if fname in self._fields:
                continue
            for el in root.xpath("//field[@name='%s']" % fname):
                parent = el.getparent()
                if parent is not None:
                    parent.remove(el)
                    changed = True
        return changed

    @api.model
    def _approval_strip_orphan_approval_fields_in_get_views(self, result):
        """get_views 合并结果里，剔除已卸载的 x_approval_* 字段节点。"""
        views_data = result.get('views') or {}
        if not isinstance(views_data, dict):
            return
        for vtype, vdata in views_data.items():
            if vtype != 'form' or not isinstance(vdata, dict):
                continue
            arch = vdata.get('arch')
            if not arch or not isinstance(arch, str):
                continue
            try:
                root = etree.fromstring(arch.encode('utf-8'))
            except etree.XMLSyntaxError:
                continue
            if self._approval_strip_orphan_field_nodes(root):
                vdata['arch'] = etree.tostring(root, encoding='unicode')

    @api.model
    def _approval_ensure_models_fields_in_get_views(self, result):
        """审批字段在 get_views 解析 arch 之后才注入，需补全 models.fields 元数据。

        否则直接打开表单时 OWL 报 x_approval_status field is undefined；
        先打开列表再进表单时，可能因多次加载碰巧带上字段定义。
        无 using 流时若 arch 里仍有这些字段（历史视图或停用流残留），同样补元数据。
        """
        approval_field_names = [
            fname for fname in self._APPROVAL_STRIP_FIELD_NAMES if fname in self._fields
        ]
        if not approval_field_names:
            return

        # 检查 form 或 tree 视图是否已注入审批字段
        has_approval_field = False
        for vt in ('form', 'list'):
            v = (result.get('views') or {}).get(vt)
            if v and isinstance(v, dict):
                a = v.get('arch') or ''
                if isinstance(a, bytes):
                    a = a.decode('utf-8')
                    v['arch'] = a
                if 'x_approval_status' in a or 'x_approval_state' in a:
                    has_approval_field = True
                    break
        if not has_approval_field:
            return

        IrUiView = self.env['ir.ui.view']
        field_attrs = IrUiView._get_view_field_attributes()
        models = result.setdefault('models', {})
        model_entry = models.setdefault(self._name, {})
        fields_meta = dict(model_entry.get('fields') or {})
        fields_meta.update(self.fields_get(allfields=approval_field_names, attributes=field_attrs))
        model_entry['fields'] = fields_meta
        models[self._name] = model_entry

    # #################################################
    # 私有方法
    # #################################################
    def approval_create_flow(self):
        """创建审批流程，与视图无关"""
        values = []
        for res in self:
            flow = res.approval_get_flow()
            if not flow:
                continue

            vals = {
                'flow_id': flow.id,
                'res_model': self._name,
                'res_id': res.id,
            }
            if flow.multi_stage_approval:
                vals.update({
                    'multi_stage_field_id': flow.multi_stage_field_id.id,
                    'multi_stage_value': flow.multi_stage_value
                })

            values.append(vals)

        if values:
            self.env['web.approval.instance'].create(values)

    def approval_get_flow(self):
        """获取记录的审批流程，"""

        def has_company_has_condition():
            """有适用公司有条件的审批流程"""
            args = domain[:]
            args.extend([('company_ids', 'in', [company_id]), ('condition', '!=', False)])
            fs = flow_obj.search(args, order='id desc')
            return fs.filtered(lambda x: res_id in self.search(safe_eval(x.condition)).ids)

        def has_company_no_condition():
            """有适用公司无条件的审批流程"""
            args = domain[:]
            args.extend([('company_ids', 'in', [company_id]), ('condition', '=', False)])
            return flow_obj.search(args, order='id desc')

        def no_company_has_condition():
            """无适用公司有条件的审批流程"""
            args = domain[:]
            args.extend([('company_ids', '=', False), ('condition', '!=', False)])
            fs = flow_obj.search(args, order='id desc')
            return fs.filtered(lambda x: res_id in self.search(safe_eval(x.condition)).ids)

        def no_company_no_condition():
            """无适用公司无条件的审批流程"""
            args = domain[:]
            args.extend([('company_ids', '=', False), ('condition', '=', False)])
            return flow_obj.search(args, order='id desc')

        if not self._approval_model_has_using_flow():
            return

        flow_obj = self.env['web.approval.flow']

        res_id = self.id
        company = getattr(self, 'company_id', False)  # 公司字段
        domain = [('model_name', '=', self._name), ('state', '=', 'using')]
        if company:
            company_id = company.id

            flows = has_company_has_condition()  # 有适用公司有条件的审批流程
            if not flows:
                flows = has_company_no_condition()  # 有适用公司无条件的审批流程
                if not flows:
                    flows = no_company_has_condition()  # 无适用公司有条件的审批流程
                    if not flows:
                        flows = no_company_no_condition()  # 无适用公司无条件的审批流程

        else:
            flows = no_company_has_condition()  # 无适用公司有条件的审批流程
            if not flows:
                flows = no_company_no_condition()  # 无适用公司无条件的审批流程

        if not flows:
            return

        flow = flows[0]
        multi_stage_approval = flow.multi_stage_approval  # 多阶段审批
        multi_stage_field_name = flow.multi_stage_field_id.name  # 审批字段名称
        if not multi_stage_approval:
            return flow

        value = getattr(self, multi_stage_field_name, None)  # 记录字段值
        flows = flows.filtered(lambda x: x.multi_stage_value == value)
        if not flows:
            return

        return flows[0]

    def _approval_model_has_using_flow(self):
        """单据是否有正在使用中的审批流程"""
        return bool(self.env['web.approval.flow'].search([('model_name', '=', self._name), ('state', 'in', ['using'])]))

    def _approval_unlink_flow(self):
        # 删除审批记录，直接返回，否则会递归
        res_model = self._name
        if res_model.startswith('ir.') or res_model.startswith('res.') or res_model in ['web.approval.instance']:
            return

        instances = self.env['web.approval.instance'].search(
            [('res_model', '=', res_model), ('res_id', 'in', self.ids)])
        if instances:
            instances.unlink()

    def _approval_patch_views(self, result):
        """给视图安装js_class属性"""
        try:
            self._approval_patch_views_inner(result)
        except Exception as e:
            _logger.warning('web_approval: _approval_patch_views failed for %s: %s', self._name, str(e))

    def _approval_patch_views_inner(self, result):
        # 只给使用中的审批流注入按钮和字段。已停用(deprecated)的流即使还留着
        # x_approval_* 手动字段，也不得注入：否则 arch 有字段、元数据因无 using 流不补，
        # OWL 直接打开表单时报 x_approval_status field is undefined。
        if not self._approval_model_has_using_flow():
            return
        # 审批流「确认」后才会创建 x_approval_status 等手动字段；未安装时注入视图会导致 OWL 解析报错
        if 'x_approval_status' not in self._fields:
            return

        approval_model = self.env['web.approval.model'].sudo().search([('model_name', '=', self._name)])
        for view_type in result['views']:
            view = result['views'][view_type]
            view_id = view['id']

            # 列表视图：注入审批状态字段
            if view_type == 'list':
                try:
                    arch = view['arch']
                    if isinstance(arch, bytes):
                        arch = arch.decode('utf-8')
                        view['arch'] = arch
                    root = etree.fromstring(arch)
                    list_elements = root.xpath('//list')
                    if not list_elements:
                        # 兼容旧版 tree 标签
                        list_elements = root.xpath('//tree')
                    if list_elements:
                        list_elements[0].append(etree.Element('field', {
                            'name': 'x_approval_status', 'column_invisible': '1',
                        }))
                        list_elements[0].append(etree.Element('field', {
                            'name': 'x_approval_state',
                            'widget': 'approval_status_list',
                        }))
                        # 注入批量审批按钮
                        header_elem = root.find('.//header')
                        if header_elem is None:
                            header_elem = etree.Element('header')
                            root.insert(0, header_elem)
                        # 检查是否已有批量审批按钮，避免重复
                        existing = header_elem.xpath(
                            "button[@name='%(action)d']" % {
                                'action': self.env.ref(
                                    'web_approval.action_batch_approval_wizard').id
                            }
                        )
                        if not existing:
                            header_elem.append(etree.Element('button', {
                                'name': str(self.env.ref(
                                    'web_approval.action_batch_approval_wizard').id),
                                'type': 'action',
                                'string': 'Batch Approval',
                                'class': 'btn-primary',
                            }))
                        # 注入批量提交按钮
                        existing = header_elem.xpath(
                            "button[@name='%(action)d']" % {
                                'action': self.env.ref(
                                    'web_approval.action_batch_commit_wizard').id
                            }
                        )
                        if not existing:
                            header_elem.append(etree.Element('button', {
                                'name': str(self.env.ref(
                                    'web_approval.action_batch_commit_wizard').id),
                                'type': 'action',
                                'string': 'Batch Submit',
                                'class': 'btn-primary',
                            }))
                    view['arch'] = etree.tostring(root)
                except Exception as e:
                    _logger.warning('web_approval: Failed to inject list view fields for %s: %s',
                                    self._name, str(e))
                continue

            if view_type not in ['form']:
                continue

            if approval_model.form_view_ids and view_id not in approval_model.form_view_ids.ids:
                continue

            root = etree.fromstring(view['arch'])

            editable_fields = approval_model.modify_field_ids.mapped("name")

            for node in root.xpath("//field"):
                name = node.get("name")

                if name in editable_fields:
                    node.set(
                        "readonly",
                        "0"
                    )

            form_elements = root.xpath('//form')
            if not form_elements:
                continue

            form_element = form_elements[0]
            div = etree.Element('div', {'name': 'approval_status'})
            form_element.append(div)
            # 安装字段
            field = etree.Element('field', {'name': 'x_approval_status', 'invisible': '1'})
            sheet_elements = root.xpath('//sheet')
            if not sheet_elements:
                form_element.append(field)
            else:
                sheet_elements[0].append(field)

            header_elements = root.xpath('//header')
            if not header_elements:
                header_element = etree.Element('header')
            else:
                header_element = header_elements[0]

            form_element.insert(0, header_element)

            # 提交按钮
            button = etree.Element('button_approval', {
                'labelField': 'commitLabel',
                'type': 'object',
                'name': 'action_approval_commit',
                'class': 'oe_highlight',
                'invisibleField': 'canCommit',
                'context': '{"instance_id": x_approval_status.commitInstanceId, "action_name": x_approval_status.commitLabel}',
            })
            header_element.append(button)

            # 取消审批
            button = etree.Element('button_approval', {
                'labelField': 'cancelLabel',
                'type': 'object',
                'name': 'action_approval_cancel',
                'invisibleField': 'canCancel',
                'confirm': _('Are you sure you want to cancel this approval?'),
                'context': '{"instance_id": x_approval_status.cancelInstanceId}',
            })
            header_element.append(button)

            # 审批
            button = etree.Element('button_approval', {
                'labelField': 'approvalLabel',
                'type': 'object',
                'name': 'action_approval_approval',
                'class': 'oe_highlight',
                'invisibleField': 'canApproval',
                'context': '{"step_id": x_approval_status.approvalStepId, '
                           '"action_name": x_approval_status.approvalLabel, '
                           '"approval_form_view_id": x_approval_status.approvalFormViewId}',
            })
            header_element.append(button)

            view['arch'] = etree.tostring(root)

    def _compute_approval_status(self):
        """计算审批状态"""
        for rec in self:
            instance_obj = self.env['web.approval.instance']

            approval_instances = [{
                'id': instance.id,
                'flow_id': instance.flow_id.id,
                'name': instance.flow_id.name,
                'state': instance.state,
                'stateLabel': dict(STATES)[instance.state],
            } for instance in
                instance_obj.search([('res_model', '=', rec._name), ('res_id', '=', rec.id)], order='id asc')]

            # steps_detail 非关键，失败不影响审批状态
            steps_detail = []
            try:
                active = approval_instances[-1] if approval_instances else None
                if active:
                    flow = self.env['web.approval.flow'].browse(active.get('flow_id'))
                    node_order = []
                    if flow:
                        current = flow.node_ids.filtered(lambda n: n.ttype == 'start')
                        visited = set()
                        while current and current.id not in visited:
                            visited.add(current.id)
                            node_order.append(current.id)
                            nxt = flow.link_ids.filtered(lambda l: l.source_node_id.id == current.id)
                            current = nxt[0].target_node_id if nxt else False
                    order_map = {nid: i for i, nid in enumerate(node_order)}
                    steps = self.env['web.approval.step'].search([
                        ('instance_id', '=', active['id']),
                    ])
                    logs = self.env['web.approval.log'].search([
                        ('instance_id', '=', active['id']),
                    ])
                    for step in sorted(steps, key=lambda s: order_map.get(s.node_id.id, 999)):
                        sls = logs.filtered(lambda l: l.step_id.id == step.id)
                        sd = {'name': step.node_id.name or '', 'state': step.state or '', 'approvers': []}
                        for emp in step.employee_ids:
                            sd['approvers'].append({
                                'name': emp.name,
                                'done': any(sl.employee_id.id == emp.id and sl.action == 'accept' for sl in sls),
                            })
                        steps_detail.append(sd)
            except Exception:
                steps_detail = []

            vals = {
                'approvalInstances': approval_instances,
                'stepsDetail': steps_detail,
                'initInstanceId': False,
                'canCommit': False, 'commitLabel': False, 'commitInstanceId': False,
                'canApproval': False, 'approvalLabel': False, 'approvalFormViewId': False,
                'approvalStepId': False, 'approvalWaitEmployees': False,
                'canCancel': False, 'cancelLabel': False, 'cancelInstanceId': False,
            }
            if approval_instances:
                init_instance_id = approval_instances[-1]['id']
                vals['initInstanceId'] = init_instance_id
                vals.update(rec.approval_get_status(init_instance_id))
            else:
                vals.update(rec.approval_get_status(False))

            rec.x_approval_status = vals

    def approval_get_status(self, instance_id):
        if instance_id:
            multi_stage_approval = self._approval_is_multi_stage(instance_id)  # 是否多阶段审批
            can_commit, commit_label, commit_instance_id = self._approval_commit_info(multi_stage_approval)
            can_approval, approval_label, approval_form_view_id, approval_step_id, approval_wait_employees = \
                self._approval_approval_info(multi_stage_approval)
            can_cancel, cancel_label, cancel_instance_id = self._approval_cancel_info(multi_stage_approval)
            return {
                'canCommit': can_commit,  # 是否显示提交
                'commitLabel': commit_label,  # 提交按钮显示的Label
                'commitInstanceId': commit_instance_id,  # 提交的实例Id

                'canApproval': can_approval,  # 是否可以审批
                'approvalLabel': approval_label,
                'approvalFormViewId': approval_form_view_id,
                'approvalStepId': approval_step_id,
                'approvalWaitEmployees': approval_wait_employees,  # 等待审批人员

                'canCancel': can_cancel,  # 是否可以取消审批
                'cancelLabel': cancel_label,
                'cancelInstanceId': cancel_instance_id,
            }
        else:
            data = []
            flows = self.env['web.approval.flow'].sudo().search(
                [('state', '=', 'using'), ('model_name', '=', self._name)])
            for flow in flows:
                if flow.condition:
                    condition = safe_eval(flow.condition)
                    res_ids = self.env[self._name].sudo().search(condition).ids
                    if self.id in res_ids:
                        data.append(flow.id)
                else:
                    data.append(flow.id)
            return {
                'canCommit': True if data else False,  # 是否显示提交
                'commitLabel': _('Submit Approval'),  # 提交按钮显示的Label
                'commitInstanceId': False,  # 提交的实例Id
            }

    def _approval_is_multi_stage(self, instance_id):
        """计算是否是多阶段审批
        有的流程需在指定条件下走审批流程，这种情况下，虽然审批模型配置了多阶段审批，但也只有一个流程，就不算多阶段审批
        """
        instance_obj = self.env['web.approval.instance']
        flow_obj = self.env['web.approval.flow']

        instance = instance_obj.browse(instance_id)
        flow = instance.flow_id
        if not flow.multi_stage_approval:
            return False

        return flow_obj.search_count([('state', '=', 'using'), ('model_id', '=', flow.model_id.id)]) > 1

    def _approval_commit_info(self, multi_stage_approval):
        """计算审批提交信息"""
        instance_obj = self.env['web.approval.instance']

        can_commit = True
        commit_label = _('Submit Approval')
        commit_instance_id = None

        # 检查是否有进行中的审批
        active_instance = instance_obj.search([
            ('res_model', '=', self._name), ('res_id', '=', self.id),
            ('state', 'in', ['approvaling']),
        ], limit=1)
        if active_instance:
            can_commit = False
            commit_label = 'Submit：%s' % active_instance.flow_id.name if multi_stage_approval else 'Submit Approval'
            commit_instance_id = active_instance.id
            return can_commit, commit_label, commit_instance_id

        # 检查是否有完成的审批（done/refuse）且没有可用的新流程
        done_instance = instance_obj.search([
            ('res_model', '=', self._name), ('res_id', '=', self.id),
            ('state', 'in', ['done', 'refuse']),
        ], limit=1)
        if done_instance:
            # 驳回后还能再次提交，只有审批完成后才不显示提交按钮
            if done_instance.state == 'done':
                can_commit = False
                commit_label = _('Approval Completed')
                commit_instance_id = done_instance.id
                return can_commit, commit_label, commit_instance_id
            # 驳回：检查是否还有可用审批流，有则显示提交按钮
            if done_instance.state == 'refuse':
                flows = self.env['web.approval.flow'].sudo().search(
                    [('state', '=', 'using'), ('model_name', '=', self._name)])
                has_flow = False
                for flow in flows:
                    if flow.condition:
                        ids = self.env[self._name].sudo().search(safe_eval(flow.condition)).ids
                        if self.id in ids:
                            has_flow = True
                            break
                    else:
                        has_flow = True
                        break
                if not has_flow:
                    can_commit = False
                    commit_label = _('Approval Rejected')
                    commit_instance_id = done_instance.id
                    return can_commit, commit_label, commit_instance_id

        # 无进行中的实例：检查是否有可用流程
        data = []
        flows = self.env['web.approval.flow'].sudo().search(
            [('state', '=', 'using'), ('model_name', '=', self._name)])
        for flow in flows:
            if flow.condition:
                condition = safe_eval(flow.condition)
                res_ids = self.env[self._name].sudo().search(condition).ids
                if self.id in res_ids:
                    data.append(flow.id)
            else:
                data.append(flow.id)
        if data:
            can_commit = True
            commit_label = 'Submit Approval'
            commit_instance_id = False
        else:
            can_commit = False
            commit_label = 'Submit Approval'
            commit_instance_id = False
        return can_commit, commit_label, commit_instance_id

    def _compute_approval_info(self):
        """Compute x_approval_instance_id / x_approval_state from approval instance.

        Both fields are injected per model and share this compute. Only assign
        fields that exist on the current model registry to avoid KeyError.
        """
        Instance = self.env['web.approval.instance']
        for res in self:
            instance = Instance.search(
                [('res_model', '=', res._name), ('res_id', '=', res.id)],
                order='id desc',
                limit=1,
            )
            if 'x_approval_instance_id' in res._fields:
                res.x_approval_instance_id = instance
            if 'x_approval_state' in res._fields:
                res.x_approval_state = instance.state if instance else ''

    def _approval_approval_info(self, multi_stage_approval):
        """计算审批信息"""
        instance_obj = self.env['web.approval.instance']
        step_obj = self.env['web.approval.step']
        log_obj = self.env['web.approval.log']
        employee_obj = self.env['hr.employee']

        can_approval = False  # 是否可以审批
        approval_label = None  # 审批按钮显示
        approval_form_view_id = None  # 审批窗体
        approval_step_id = None  # 审批步骤ID
        approval_wait_employees = ''  # 等待审批人员

        domain = [('res_model', '=', self._name), ('res_id', '=', self.id), ('state', 'in', ['approvaling'])]
        instance = instance_obj.search(domain, order='id desc', limit=1)
        if instance:
            if instance.state in ['approvaling']:
                employee_id = self.env.user.employee_id.id
                instance_id = instance.id
                sequence = instance.sequence
                steps = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                         ('state', '=', 'active'), ('employee_ids', 'in', employee_id)])
                for step in steps:
                    if not log_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                           ('step_id', '=', step.id), ('employee_id', '=', employee_id),
                                           ('action', 'in', ['accept'])]):
                        can_approval = True
                        approval_label = _('Approval：%s' % instance.flow_id.name)
                        approval_form_view_id = step.node_id.form_view_id.id
                        approval_step_id = step.id
                        break

                # 计算等待审批人员名单
                steps = step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                         ('state', '=', 'active')])
                step_empl_ids = set(steps.mapped('employee_ids').ids)  # 应审成员
                log_empl_ids = set(log_obj.search([('step_id', 'in', steps.ids)]).mapped('employee_id').ids)  # 已审批成员
                empl_ids = step_empl_ids.difference(log_empl_ids)  # 待审批成员
                approval_wait_employees = '、'.join(employee_obj.browse(empl_ids).mapped('name'))

                # 服务节点计算
                lines = step_obj.search([
                    ('instance_id', '=', instance_id),
                    ('sequence', '=', instance.sequence),
                    ('node_id.ttype', '=', 'service'),
                    ('state', 'in', ['active'])
                ])
                node_names = '，'.join(lines.mapped('node_id').mapped('name'))
                # 合并
                approval_wait_employees = '、'.join(filter(lambda x: x, [approval_wait_employees, node_names]))

                if multi_stage_approval:
                    approval_wait_employees = _(
                        '%(flow)s: waiting for %(employees)s to approve',
                        flow=instance.flow_id.name,
                        employees=approval_wait_employees,
                    )
                else:
                    approval_wait_employees = _(
                        'Waiting for %(employees)s to approve',
                        employees=approval_wait_employees,
                    )
            else:
                approval_wait_employees = _('Approval %(state)s', state=dict(STATES)[instance.state])

        return can_approval, approval_label, approval_form_view_id, approval_step_id, approval_wait_employees

    def _approval_cancel_info(self, multi_stage_approval):
        """审批取消信息"""
        can_cancel = False  # 是否可取消
        cancel_label = None  # 取消按钮显示
        cancel_instance_id = None  # 待取消的实例ID
        # if self.create_uid.id == self.env.uid:
        domain = [('res_model', '=', self._name), ('res_id', '=', self.id), ('state', 'in', ['approvaling'])]
        instance = self.env['web.approval.instance'].search(domain, limit=1)
        if instance and instance.create_uid.id == self.env.uid:
            can_cancel = True
            cancel_label = _('Cancel：%s' % instance.flow_id.name if multi_stage_approval else 'Cancel Approval')
            cancel_instance_id = instance.id

        return can_cancel, cancel_label, cancel_instance_id

    def action_approval_commit(self):
        """提交审批"""
        instance_id = self.env.context['instance_id']
        action_name = self.env.context['action_name']
        action_name = _(action_name)
        if instance_id:
            return {
                'type': 'ir.actions.act_window',
                'name': action_name,
                'res_model': 'web.approval.commit.wizard',
                'view_mode': 'form',
                'views': [[False, 'form']],
                'target': 'new',
                'context': {
                    'default_instance_id': instance_id,
                    "res_id": self.id,
                    "res_model": self._name
                }
            }
        else:
            return {
                'type': 'ir.actions.act_window',
                'name': action_name,
                'res_model': 'web.approval.commit.wizard',
                'view_mode': 'form',
                'views': [[False, 'form']],
                'target': 'new',
                'context': {
                    'default_instance_id': instance_id,
                    "res_id": self.id,
                    "res_model": self._name,
                    "default_res_id": self.id,
                    "default_res_model": self._name,
                }
            }

    def action_approval_cancel(self):
        """取消审批"""
        instance_id = self.env.context['instance_id']
        self.env['web.approval.instance'].browse(instance_id).cancel_approval()

    def action_approval_approval(self):
        step_id = self.env.context['step_id']
        action_name = self.env.context['action_name']
        approval_form_view_id = self.env.context['approval_form_view_id']

        return {
            'type': 'ir.actions.act_window',
            'name': action_name,
            'res_model': 'web.approval.approval.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'default_step_id': step_id,
                'approval_form_view_id': approval_form_view_id
            }
        }


