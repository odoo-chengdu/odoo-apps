# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from ..models.approval_instance import STATES

_logger = logging.getLogger(__name__)


class ApprovalWizard(models.TransientModel):
    _name = 'web.approval.approval.wizard'
    _description = 'Approval Wizard'

    step_id = fields.Many2one('web.approval.step', string='Approval Step')
    node_id = fields.Many2one('web.approval.node', string='Approval Node', related="step_id.node_id")
    allow_turn_to = fields.Boolean(string='Allow Transfer', related="node_id.allow_turn_to")
    allow_increase = fields.Boolean(string='Allow Co-sign', related="node_id.allow_increase")

    action = fields.Selection([
        ('accept', 'Approve'),
        ('refuse', 'Reject'),
        ('turn_to', 'Transfer'),
    ], string='Action', default='accept')
    action_copy = fields.Selection([
        ('accept', 'Approve'),
        ('refuse', 'Reject'),
    ], string='Action', default='accept')

    turn_employee_id = fields.Many2one('hr.employee', string='Transfer To')
    increase_employee_ids = fields.Many2many('hr.employee', string='Co-sign Approvers')
    proposal = fields.Text(string='Approval Comments')
    show_increase = fields.Boolean(string='Co-sign at Same Time')
    attachment_ids = fields.Many2many('ir.attachment', string='Attachments')

    @api.onchange('show_increase')
    def _onchange_show_increase(self):
        self.increase_employee_ids = [(5, 0)]

    @api.onchange('action', 'action_copy')
    def _onchange_action(self):
        return {'value': {'show_increase': False, 'turn_employee_id': False}}

    def btn_approval(self):
        """审批"""
        log_obj = self.env['web.approval.log']
        step_obj = self.env['web.approval.step']

        employee_id = self.env.user.employee_id.id
        cur_step = self.step_id
        if self.allow_turn_to:
            action = self.action
        else:
            action = self.action_copy
        turn_employee = self.turn_employee_id
        turn_employee_id = turn_employee.id

        cur_step_id = cur_step.id
        instance = cur_step.instance_id
        flow = instance.flow_id
        dont_repeat_approval = flow.model_id.dont_repeat_approval
        instance_id = instance.id
        sequence = instance.sequence
        res_id = instance.res_id
        res_model = instance.res_model
        res = self.env[res_model].with_context(approval_access_rule_pass=1).browse(res_id)

        if instance.state != 'approvaling':
            raise ValidationError(_(
                'The document is already %(state)s; approval is not allowed.',
                state=dict(STATES)[instance.state],
            ))

        if dont_repeat_approval:
            if log_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                               ('employee_id', '=', employee_id), ('action', '!=', ['commit', 'cancel'])]):
                raise ValidationError(_('You have already approved. Please do not approve again.'))
        else:
            if log_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                               ('step_id', '=', cur_step_id), ('employee_id', '=', employee_id)]):
                raise ValidationError(_('You have already approved. Please do not approve again.'))

        record_employee_ids = step_obj.search([
            ('instance_id', '=', instance_id), ('sequence', '=', sequence)]).mapped('employee_ids').ids

        vals = {
            'instance_id': instance_id,
            'step_id': cur_step_id,
            'action': action,
            'proposal': self.proposal,
            'employee_id': employee_id,
        }
        if action == 'turn_to':
            vals['turn_employee_id'] = turn_employee_id

        log_obj.create(vals)

        if action == 'accept':
            if self.show_increase:
                increase_employees = self.increase_employee_ids
                increase_employee_ids = []
                for empl in increase_employees:
                    empl_id = empl.id
                    if dont_repeat_approval:
                        if empl_id in record_employee_ids:
                            raise ValidationError(_('User %(name)s is already among approvers!', name=empl.name))
                    else:
                        if empl_id in cur_step.employee_ids.ids:
                            raise ValidationError(_(
                                'User %(name)s is already among approvers on this step!',
                                name=empl.name,
                            ))

                    increase_employee_ids.append((4, empl_id))

                if increase_employee_ids:
                    cur_step.employee_ids = increase_employee_ids

                for empl in increase_employees:
                    cur_step.approval_invite(empl)

            if dont_repeat_approval:
                for step in step_obj.search([('instance_id', '=', instance_id), ('sequence', '=', sequence),
                                             ('id', '!=', cur_step.id), ('employee_ids', '=', [employee_id]),
                                             ('ttype', 'not in', ['start', 'end'])]):
                    log_obj.create({
                        'instance_id': instance_id,
                        'step_id': step.id,
                        'employee_id': employee_id,
                        'action': action,
                        'is_repeat': True
                    })

            cur_step.active_next_step()
        elif action == 'refuse':
            instance.state = 'refuse'
            cur_step.state = 'refuse'
            instance.active = True

            action = flow.approval_refuse_auto_run
            if action:
                for action_one in action.split(','):
                    method = getattr(res.sudo(), action_one, None)
                    if not method:
                        _logger.warning('=====web_approval===== method %s not found on model %s!' % (action, res_model))
                    else:
                        method()
        else:
            if dont_repeat_approval:
                if turn_employee_id in record_employee_ids:
                    raise ValidationError(_('User %(name)s is already among approvers!', name=turn_employee.name))
            else:
                if turn_employee_id in cur_step.employee_ids.ids:
                    raise ValidationError(_(
                        'User %(name)s is already among approvers on this step!',
                        name=turn_employee.name,
                    ))

            cur_step.employee_ids = [(4, turn_employee_id)]
            cur_step.approval_invite(turn_employee)
