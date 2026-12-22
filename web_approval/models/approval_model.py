# -*- coding: utf-8 -*-
import inspect
import sys

from odoo import fields, models, api


class ApprovalModel(models.Model):
    _name = 'web.approval.model'
    _description = 'Approval Model'
    _rec_name = 'model_name'

    def _get_model_domain(self):
        all_cls = inspect.getmembers(sys.modules[__name__], inspect.isclass)
        # 排除当前的对象
        odoo_cls = [getattr(cls[1], '_name', None) for cls in all_cls if cls[1].__bases__[0].__name__ == 'Model']

        # 排除临时对象models.TransientModel
        odoo_cls += [model.model for model in self.env['ir.model'].search(
            ['|', '|', '|', ('transient', '=', True), ('model', '=like', 'web.approval.%'),
             ('model', '=like', 'ir.%'), ('model', '=like', 'res.%')])]

        return [('model', 'not in', odoo_cls)]

    model_id = fields.Many2one('ir.model', 'Model', domain=lambda self: self._get_model_domain(), required=False,
                               ondelete='cascade')
    model_name = fields.Char(string='Model Name', related='model_id.model', store=True)
    tree_view_id = fields.Many2one('ir.ui.view', required=False, string='Apply Tree View', help='List view for approval navigation')
    form_view_ids = fields.Many2many('ir.ui.view', 'approval_model_form_view_rel', 'approval_model_id', 'view_id',
                                     required=False, string='Apply Form View')
    multi_stage_approval = fields.Boolean('Multi-stage Approval', help='Documents at different stages or statuses can execute different approval flows')
    multi_stage_field_id = fields.Many2one('ir.model.fields', 'Multi-stage Approval Field')
    dont_repeat_approval = fields.Boolean('Do Not Repeat Approval', default=True,
                                          help='In the same approval flow, if the same approver needs to approve multiple times, they only need to approve once')

    modify_field_ids = fields.Many2many('ir.model.fields','approval_model_modify_field_rel','approval_model_id','field_id',string='Editable Fields',domain="[('model_id','=',model_id),('readonly','=',False)]")


    _model_id_uniq = models.Constraint(
        'unique(model_id)',
        'Model must be unique!',
    )

    @api.onchange('model_id')
    def _onchange_model_id(self):
        if self.model_id:
            model = self.model_id
            vals = {}

            views = model.view_ids.filtered(lambda x: x.type == 'tree')
            if len(views) == 1:
                vals['tree_view_ids'] = [(5, 0), (4, views.id)]

            views = model.view_ids.filtered(lambda x: x.type == 'form')
            if len(views) == 1:
                vals['form_view_ids'] = [(5, 0), (4, views.id)]

            return {'value': vals}



