# -*- coding: utf-8 -*-
from odoo import models, fields


class IrModelFields(models.Model):
    _inherit = 'ir.model.fields'

    def _instanciate_attrs(self, field_data):
        """将字段的compute值改为字符串，以避免报找不到方法错误"""
        attrs = super()._instanciate_attrs(field_data)
        if field_data['name'] == 'x_approval_status':
            attrs['compute'] = '_compute_approval_status'
        if field_data['name'] == 'x_approval_instance_id':
            attrs['compute'] = '_compute_approval_info'
        if field_data['name'] == 'x_approval_state':
            attrs['compute'] = '_compute_approval_info'

        return attrs

    # def _add_manual_fields(self, model):
    #     """在添加手动创建的字段时，添加审批相关的字段"""
    #     super()._add_manual_fields(model)
    #     self._add_approval_fields(model)
    #
    # def _add_approval_fields(self, model):
    #     """添加审批相关的字段"""
    #     if model.is_transient() or not model._auto or model._name.startswith('web.approval.') or model._name.startswith(
    #             'ir.'):
    #         return
    #
    #     x_approval_instance_id = fields.Many2one('web.approval.instance', '当前审批记录', compute='_compute_approval_info')
    #
    #     model._add_field('x_approval_instance_id', x_approval_instance_id)


