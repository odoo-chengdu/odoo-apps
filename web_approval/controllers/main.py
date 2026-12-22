# -*- coding: utf-8 -*-
import logging

from odoo import http
from odoo.addons.web.controllers.dataset import DataSet
from odoo.addons.web.controllers.utils import clean_action
from odoo.service.model import call_kw
from odoo.exceptions import ValidationError
from odoo.http import request

def check_method_name(name):
    """Odoo 20 shim: helper removed from public models API."""
    if not isinstance(name, str) or name.startswith('_'):
        raise AttributeError(name)


_logger = logging.getLogger(__name__)


class DiagramView(http.Controller):

    @http.route('/web/dataset/instance_get_info', type='jsonrpc', auth="user")
    def instance_get_info(self, model_name, res_id=None):
        """获取审批流实例信息

        获取是否显示提交审批按钮，审批流状态以及审批流实例节点信息

        :param model_name:  模型名称
        :param res_id:      记录ID
        """

        return request.env['approval.flow.instance'].instance_get_info(model_name, res_id)

    @http.route('/web/dataset/control_approval', type='jsonrpc', auth="user")
    def control_approval(self, model_name, res_id, action_type):
        """控制审批流实例的提交或者取消

        :param model_name:  模型名称
        :param res_id:      记录ID
        :param action_type: 操作类型

        :return message:
        """
        if action_type == 'commit_approval':
            request.env['approval.flow.instance'].instance_commit(model_name, res_id)
            message = {'state': 1}
        elif action_type == 'cancel_approval':
            instance = request.env['approval.flow.instance'].instance_get(model_name, res_id)
            if instance:
                instance.instance_cancel()
                message = {'state': 1}
            else:
                message = {'state': 0, 'message': 'Cancel approval failed: no approval flow instance found for this record!'}
        else:
            message = {'state': 0, 'message': 'Invalid action type!'}

        return message

    @http.route('/web/dataset/delete_turn_to', type='jsonrpc', auth="user")
    def delete_turn_to(self, instance_node_id):
        """删除转签的审批

        :param instance_node_id: 审批流实例节点ID
        :return message:
        """
        instance_node = request.env['approval.flow.instance.node'].browse(instance_node_id)
        approval = instance_node.approval_ids.filtered(lambda x: x.origin_user == request.env.user)
        if approval:
            approval.turn_to_delete()
            message = {'state': 1, 'message': 'Turn-to-delete succeeded!'}
        else:
            message = {'code': 0, 'message': 'Turn-to-delete failed!'}

        return message



class MyDataSet(DataSet):
    @http.route()
    def call_button(self, model, method, args, kwargs):
        """拦截前端按钮调用的方法"""

        # 拦截动作
        if method not in ['action_approval_commit','action_approval_cancel','action_approval_approval']:
            if request.env.registry.models.get('web.approval.flow'):
                for res_id in args[0]:
                    approval_flow = request.env['web.approval.flow'].approval_flow_get(model, res_id)
                    if approval_flow:
                        approval_flow = approval_flow.filtered(lambda x: x.state == 'using')
                    if not approval_flow:
                        continue
                    # before_cnt: ANY-instance across matching flows (not every flow)
                    before_flows = []
                    for af in approval_flow:
                        before_list = [m.strip() for m in (af.approval_before_cnt_run or '').split(',') if m.strip()]
                        if method in before_list:
                            before_flows.append(af)
                    if before_flows:
                        has_any_instance = False
                        for af in before_flows:
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(
                                af.id, model, res_id)
                            if instance:
                                has_any_instance = True
                                break
                        if not has_any_instance:
                            raise ValidationError('Approval not submitted, this action is not allowed.')

                    for approval_flow_one in approval_flow:
                        approval_flow_id = approval_flow_one.id
                        approval_can_run = approval_flow_one.approval_can_run
                        approval_after_cnt_run = approval_flow_one.approval_after_cnt_run

                        if approval_can_run and method in approval_can_run:
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(approval_flow_id,model, res_id)
                            approval_cnt_run = approval_flow_one.approval_cnt_run
                            if approval_can_run:
                                approval_can_run = map(lambda x: x.strip(), approval_can_run.split(','))
                                if method in approval_can_run and instance and instance.state != 'done':
                                    raise ValidationError('Approval is not yet completed, this action is not allowed!')

                            if approval_cnt_run:
                                approval_cnt_run = map(lambda x: x.strip(), approval_cnt_run.split(','))
                                if method in approval_cnt_run and instance and instance.state in ['done','refuse']:
                                    raise ValidationError('Approval is already completed, this action is not allowed!')
                        if approval_after_cnt_run and method in approval_after_cnt_run:
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(approval_flow_id,
                                                                                                       model, res_id)
                            approval_after_cnt_run = map(lambda x: x.strip(), approval_after_cnt_run.split(','))
                            if method in approval_after_cnt_run and instance and instance.state == 'approvaling':
                                raise ValidationError('Approval is in progress, this action is not allowed!')

        _logger.debug(f'{model}, {method}, {args}')
        return super(MyDataSet, self).call_button(model, method, args, kwargs)

    @http.route()
    def call_kw(self, model, method, args, kwargs, path=None):
        """拦截前端按钮调用的方法"""

        # 拦截动作
        if method not in ['action_approval_commit', 'action_approval_cancel', 'action_approval_approval']:
            if request.env.registry.models.get('web.approval.flow') and args:
                res_ids = args[0] if isinstance(args[0], list) else [args[0]]
                for res_id in res_ids:
                    approval_flow = request.env['web.approval.flow'].approval_flow_get(model, res_id)
                    if not approval_flow:
                        continue
                    approval_flow = approval_flow.filtered(lambda x: x.state == 'using')
                    if not approval_flow:
                        continue
                    # before_cnt: ANY-instance across matching flows (not every flow)
                    before_flows = []
                    for af in approval_flow:
                        before_list = [m.strip() for m in (af.approval_before_cnt_run or '').split(',') if m.strip()]
                        if method in before_list:
                            before_flows.append(af)
                    if before_flows:
                        has_any_instance = False
                        for af in before_flows:
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(
                                af.id, model, res_id)
                            if instance:
                                has_any_instance = True
                                break
                        if not has_any_instance:
                            raise ValidationError('Approval not submitted, this action is not allowed.')

                    for approval_flow_one in approval_flow:
                        approval_flow_id = approval_flow_one.id
                        approval_can_run = approval_flow_one.approval_can_run
                        approval_after_cnt_run = approval_flow_one.approval_after_cnt_run

                        if approval_can_run and method in approval_can_run:
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(approval_flow_id,
                                                                                                       model, res_id)
                            approval_cnt_run = approval_flow_one.approval_cnt_run
                            if approval_can_run:
                                approval_can_run = map(lambda x: x.strip(), approval_can_run.split(','))
                                if method in approval_can_run and instance and instance.state != 'done':
                                    raise ValidationError('Approval is not yet completed, this action is not allowed!')

                            if approval_cnt_run:
                                approval_cnt_run = map(lambda x: x.strip(), approval_cnt_run.split(','))
                                if method in approval_cnt_run and instance and instance.state in ['done', 'refuse']:
                                    raise ValidationError('Approval is already completed, this action is not allowed!')
                        if approval_after_cnt_run and (
                            method in approval_after_cnt_run or
                            (method == 'web_save' and 'write' in approval_after_cnt_run) or
                            (method == 'web_save' and 'unlink' in approval_after_cnt_run) or
                            (method == 'web_create' and 'create' in approval_after_cnt_run)
                        ):
                            _logger.info(f'[web_approval] approval_after_cnt_run check: method={method}, after_cnt={approval_after_cnt_run}')
                            instance = request.env['web.approval.instance'].approval_flow_instance_get(approval_flow_id,
                                                                                                       model, res_id)
                            _logger.info(f'[web_approval] instance={instance}, state={instance.state if instance else None}')
                            approval_after_cnt_run = map(lambda x: x.strip(), approval_after_cnt_run.split(','))
                            # 用原始 method 名去匹配（web_save → write, web_create → create）
                            check_method = method
                            if method == 'web_save':
                                check_method = 'write'
                            elif method == 'web_create':
                                check_method = 'create'
                            if check_method in approval_after_cnt_run and instance and instance.state == 'approvaling':
                                raise ValidationError('Approval is in progress, this action is not allowed!')

        _logger.info(f'[web_approval] call_kw: model={model}, method={method}, args={args}')
        return super(MyDataSet, self).call_kw(model, method, args, kwargs, path=path)

