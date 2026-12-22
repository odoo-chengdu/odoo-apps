# -*- coding: utf-8 -*-
from odoo import fields, models,api

APPROVAL_ACTIONS = [
    ('commit', 'Submit'),
    ('accept', 'Approve'),
    ('refuse', 'Reject'),
    ('turn_to', 'Transfer'),
    ('proxy', 'Delegate'),
    ('cancel', 'Cancel'),
    ('end', 'End'),
]


class ApprovalLog(models.Model):
    _name = 'web.approval.log'
    _description = 'Approval Log'

    instance_id = fields.Many2one('web.approval.instance', 'Approval Instance', ondelete='cascade')
    step_id = fields.Many2one('web.approval.step', 'Approval Step')
    node_id = fields.Many2one('web.approval.node', 'Approval Node', related="step_id.node_id", store=1)
    sequence = fields.Integer('Batch No.', related="step_id.sequence", store=1)
    employee_id = fields.Many2one('hr.employee', 'Approver')

    action = fields.Selection(APPROVAL_ACTIONS, 'Action')
    # action_date = fields.Datetime('动作时间')
    proposal = fields.Text('Approval Comment')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'approval_log_attachment_rel',
        'log_id', 'attachment_id',
        string='Attachments')
    is_repeat = fields.Boolean(help='If the flow does not allow repeated approval, this field is True for all but the first approval of the same user. Used to hide this record when displaying approval logs.')
    turn_employee_id = fields.Many2one('hr.employee', 'Transfer Approver', help='When action is Transfer, select the transfer approver')
    @api.model_create_multi
    def create(self, vals_list):
        res = super(ApprovalLog, self).create(vals_list)
        return res

