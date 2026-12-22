# -*- coding: utf-8 -*-
from odoo import _, fields, models, api
from odoo.tools.safe_eval import safe_eval
from odoo.exceptions import ValidationError


class ApprovalFlowNode(models.Model):
    _name = 'web.approval.node'
    _description = 'Approval Node'

    flow_id = fields.Many2one('web.approval.flow', 'Approval Flow', ondelete='cascade')

    name = fields.Char('Name', required=True)
    ttype = fields.Selection([
        ('start', 'Start Node'),
        ('step', 'User Node'),
        ('end', 'End Node'),
        ('service', 'Service Node')], 'Node Type', default='step')
    ttype_copy = fields.Selection([('step', 'User Node'), ('service', 'Service Node')], 'Node Type',
                                  default='step', help='For UI control')

    allow_custom_employee = fields.Boolean('Allow Custom Approver', default=True,
                                           help="When submitting for approval, allow the submitter to choose which people participate in the approval")
    allow_turn_to = fields.Boolean('Allow Transfer', default=True, help='When approving, the approver can transfer approval authority to another person')
    allow_increase = fields.Boolean('Allow Countersign', default=True)

    model_id = fields.Many2one(related='flow_id.model_id', string='Model', store=True)
    model_name = fields.Char(related='flow_id.model_name', string='Model Name', store=True)

    approval_type = fields.Selection([
        ('parent', 'Direct Manager'),
        ('department_head', 'Department Head'),
        ('jobs', 'Job Position'),
        ('employees', 'Specified Employees'),
        ('field', 'Specified Field')], 'Approval Type')
    parent_level = fields.Integer('Parent Level', default=1,
                                  help='For Direct Manager type: 1=direct manager, 2=manager\'s manager, 3=two levels up, etc.')

    job_id = fields.Many2one('hr.job', 'Approval Job')
    employee_ids = fields.Many2many('hr.employee', string='Approvers')
    field_ids = fields.Many2many(
        'ir.model.fields',
        'web_approval_node_field_rel',
        'approval_node_id',
        'ir_model_field_id',
        string='Approval Fields',
        domain="[('model', '=', model_name), ('ttype', 'in', ['many2one', 'many2many']), ('relation', '=', 'hr.employee')]",
        help='Read employees from multiple fields on the document (many2one / many2many pointing to hr.employee), merge and deduplicate as approvers.',
    )

    out_condition = fields.Selection([('all', 'All'), ('some', 'Some')], 'Outgoing Constraint', default='all',
                                     help='all: All approvers of this node must approve before transitioning out; some: The specified number of approvers must approve before transitioning out')
    out_count = fields.Integer('Approval Pass Count', help='The specified number of approvers must approve before transitioning out of this node')

    in_condition = fields.Selection([('all', 'All'), ('some', 'Some')], 'Incoming Constraint', default='all',
                                    help='all: All predecessor nodes must pass before transitioning into this node; some: The specified number of predecessor nodes must pass before transitioning into this node')
    in_count = fields.Integer('Predecessor Node Approval Pass Count', help='The specified number of predecessor nodes must pass before transitioning into this node')

    in_link_ids = fields.One2many('web.approval.link', 'target_node_id', 'Incoming Links')
    out_link_ids = fields.One2many('web.approval.link', 'source_node_id', 'Outgoing Links')

    in_action = fields.Char('Incoming Action', help='Model method name')
    out_action = fields.Char('Outgoing Action', help='Model method name')

    mail_notify_on_enter = fields.Boolean(
        string='Email on Arrival',
        default=False,
        help='When this user node becomes active, send an approval invitation email to the approvers of this node.',
    )

    service_out_action = fields.Char('Outgoing Condition or Action', help='Used by service nodes, model method or domain format string')
    form_view_id = fields.Many2one('ir.ui.view', string='Approval Form View', help='View loaded in the approval popup')

    position_x = fields.Integer()
    position_y = fields.Integer()
    size_width = fields.Integer()
    size_height = fields.Integer()
    graph_id = fields.Char()

    @api.onchange('ttype_copy')
    def _onchange_ttype_copy(self):
        if self.ttype_copy == 'step':
            return {
                'value': {
                    'ttype': self.ttype_copy,
                    'approval_type': False,
                    'in_condition': 'all',
                    'out_condition': 'all',
                    'service_out_action': False,
                    'form_view_id': False
                }
            }
        return {
            'value': {
                'ttype': self.ttype_copy,
                'approval_type': False,
                'in_condition': False,
                'out_condition': False,
                'service_out_action': False,
                'form_view_id': False
            }
        }

    @api.onchange('approval_type')
    def _onchange_approval_type(self):
        return {
            'value': {
                'job_id': False,
                'employee_ids': False,
                'field_ids': [(6, 0, [])],
            }
        }

    @api.onchange('out_condition')
    def _onchange_out_condition(self):
        return {'value': {'out_count': False}}

    @api.onchange('in_condition')
    def _onchange_in_condition(self):
        return {'value': {'in_count': False}}

    def _get_employees_merged_from_document(self, record):
        """将配置的多个字段上的 hr.employee 合并去重（保持顺序）。"""
        self.ensure_one()
        Employee = self.env['hr.employee']
        seen = set()
        ordered_ids = []
        for field in self.field_ids:
            value = getattr(record, field.name, None)
            if value is False or value is None:
                continue
            if field.ttype == 'many2one':
                emp = value
                if emp and emp.id not in seen:
                    seen.add(emp.id)
                    ordered_ids.append(emp.id)
            elif field.ttype == 'many2many':
                for emp in value:
                    if emp.id not in seen:
                        seen.add(emp.id)
                        ordered_ids.append(emp.id)
        return Employee.browse(ordered_ids)

    @api.constrains('approval_type', 'field_ids')
    def _check_field_ids_required_for_field_type(self):
        for node in self:
            if node.approval_type == 'field' and node.ttype == 'step' and not node.field_ids:
                raise ValidationError('When approval type is "Specified Field", please select at least one approval field.')

    @api.constrains('approval_type', 'field_ids', 'model_name')
    def _check_field_ids_are_employee_fields(self):
        for node in self:
            if node.approval_type != 'field':
                continue
            for field in node.field_ids:
                f = field.sudo()
                if f.model != node.model_name:
                    raise ValidationError(
                        'Approval field "%s" does not belong to the current flow model, please reselect.' % (f.field_description or f.name)
                    )
                if f.ttype not in ('many2one', 'many2many') or f.relation != 'hr.employee':
                    raise ValidationError(
                        'Approval field "%s" must be a single or multi-select field pointing to employee (hr.employee).' % (f.field_description or f.name)
                    )

    @api.constrains('in_action')
    def _check_in_action(self):
        """校验in_action和out_action字段值"""
        for node in self:
            res = self.check_action(node.model_name, node.in_action, 'Incoming Action')
            if not res['state']:
                raise ValidationError(res['msg'])

    @api.constrains('out_action')
    def _check_out_action(self):
        """校验in_action和out_action字段值"""
        for node in self:
            res = self.check_action(node.model_name, node.out_action, 'Outgoing Action')
            if not res['state']:
                raise ValidationError(res['msg'])

    @api.constrains('service_out_action')
    def _check_service_out_action(self):
        for node in self:
            res = self.check_service_out_action(node.model_name, node.service_out_action)
            if not res['state']:
                raise ValidationError(res['msg'])

    @api.model_create_multi
    def create(self, vals_list):
        """默认size和graph_id"""
        for vals in vals_list:
            ttype = vals.get('ttype')
            if not ttype:
                ttype_copy = vals['ttype_copy']
                ttype = ttype_copy
                vals['ttype'] = ttype_copy

            vals['size_width'] = vals.get('size_width') or (50 if ttype in ['start', 'end'] else 100)
            vals['size_height'] = vals.get('size_height') or (50 if ttype in ['start', 'end'] else 60)

        nodes = super(ApprovalFlowNode, self).create(vals_list)
        for node, vals in zip(nodes, vals_list):
            if not vals.get('graph_id'):
                node.graph_id = 'node_%s' % node.id

        return nodes

    def write(self, vals):
        ttype = vals.get('ttype')
        if ttype and ttype in ['step', 'service']:
            vals['ttype_copy'] = ttype

        return super().write(vals)

    @api.model
    def check_action(self, model_name, action, name):
        """校验Incoming Action和Outgoing Action"""
        model_obj = self.env[model_name]
        if action and not getattr(model_obj, action, None):
            return {'state': 0, 'msg': '%s: %s does not exist' % (name, action)}

        return {'state': 1}

    @api.model
    def check_service_out_action(self, model_name, service_out_action):
        """验证服务节点迁出条件或动作"""
        if not service_out_action:
            return {'state': 1}

        if getattr(self.env[model_name], service_out_action, None):
            return {'state': 1}

        error = False
        try:
            condition = safe_eval(service_out_action)
            self.env[model_name].search(condition)
        except ValueError:
            error = True

        if error:
            return {'state': 0, 'msg': 'Method does not exist or expression error'}

        return {'state': 1}




class ApprovalNodeDisplay(models.Model):
    _inherit = 'web.approval.node'

    @api.depends('name')
    @api.depends_context('lang')
    def _compute_display_name(self):
        # 开始/结束节点存储名为 Start/End，界面按当前语言显示；存储值不变
        for rec in self:
            rec.display_name = {'Start': _('Start'), 'End': _('End')}.get(rec.name, rec.name or '')
