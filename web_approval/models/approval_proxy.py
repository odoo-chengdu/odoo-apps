# -*- coding: utf-8 -*-
from datetime import datetime

from odoo import fields, models, api
from odoo.exceptions import ValidationError


class ApprovalProxy(models.Model):
    _name = 'web.approval.proxy'
    _description = 'Approval Proxy'

    flow_id = fields.Many2one('web.approval.flow', 'Approval Flow', required=True)
    employee_id = fields.Many2one('hr.employee', 'Employee', default=lambda self: self.env.user.employee_id)
    date_from = fields.Date('Start Date', required=True)
    date_to = fields.Date('End Date', required=True)
    proxy_employee_id = fields.Many2one('hr.employee', 'Proxy')

    state = fields.Selection([('valid', 'Valid'), ('expire', 'Expired')], 'Status')

    @api.model_create_multi
    def create(self, vals_list):
        records = super(ApprovalProxy, self).create(vals_list)
        for res in records:
            res.state = self._get_state(res.date_from, res.date_to)
        return records

    def write(self, vals):
        result = super(ApprovalProxy, self).write(vals)
        if 'state' in vals:
            return result

        for res in self:
            state = self._get_state(res.date_from, res.date_to)
            if res.state != state:
                res.state = state
        return result

    @api.constrains('date_from', 'date_to')
    def _check_date(self):
        for res in self:
            if res.date_from > res.date_to:
                raise ValidationError('Start date cannot be later than end date!')

    @staticmethod
    def _get_state(date_from, date_to):
        today = datetime.now().date()

        state = 'expire'
        if date_from <= today <= date_to:
            state = 'valid'

        return state

    def _cron_compute_approval_proxy_state(self):
        """计算审批代理状态"""
        for res in self.search([('state', '=', 'valid')]):
            state = self._get_state(res.date_from, res.date_to)
            if res.state != state:
                res.state = state


class ApprovalProxyRecord(models.Model):
    _name = 'web.approval.proxy.record'
    _description = 'Approval Proxy Record'

    step_id = fields.Many2one('web.approval.step', 'Approval Step', ondelete='cascade')
    proxy_id = fields.Many2one('web.approval.proxy', 'Approval Proxy', ondelete="cascade")
    employee_id = fields.Many2one('hr.employee', 'Principal', help='The person who initiated the proxy')
    proxy_employee_id = fields.Many2one('hr.employee', 'Proxy')


