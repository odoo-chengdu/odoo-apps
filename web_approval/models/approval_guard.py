# -*- coding: utf-8 -*-
"""Approval gate helper on base (call from business models; no hard dep on mrp/po)."""
from odoo import models
from odoo.exceptions import ValidationError


class BaseApprovalGuard(models.AbstractModel):
    _inherit = 'base'

    def _web_approval_check_method(self, method_name):
        """Block RPC confirm when approval flow requires submit/complete.

        before_cnt: if multiple using flows list this method in approval_before_cnt_run,
        allow when ANY of them has an approval instance for the record (do not require
        every matching flow to have its own instance). can_run / after_cnt / cnt_run
        stay per-flow: only enforce when that flow has an instance.
        """
        if not self:
            return True
        if 'web.approval.flow' not in self.env:
            return True
        Flow = self.env['web.approval.flow']
        Instance = self.env['web.approval.instance']
        model_name = self._name
        for rec in self:
            flows = Flow.approval_flow_get(model_name, rec.id)
            if flows:
                flows = flows.filtered(lambda x: x.state == 'using')
            if not flows:
                continue

            # before_cnt: ANY-instance across matching flows
            before_flows = flows.filtered(
                lambda f, mn=method_name: mn in [
                    m.strip() for m in (f.approval_before_cnt_run or '').split(',') if m.strip()
                ]
            )
            if before_flows:
                has_any_instance = False
                for flow in before_flows:
                    instance = Instance.approval_flow_instance_get(flow.id, model_name, rec.id)
                    if instance:
                        has_any_instance = True
                        break
                if not has_any_instance:
                    raise ValidationError(
                        'Approval not submitted, this action is not allowed.'
                    )

            # can_run / cnt_run / after_cnt: keep per-flow semantics
            for flow in flows:
                can_run = [m.strip() for m in (flow.approval_can_run or '').split(',') if m.strip()]
                if method_name in can_run:
                    instance = Instance.approval_flow_instance_get(flow.id, model_name, rec.id)
                    if instance and instance.state != 'done':
                        raise ValidationError(
                            'Approval is not yet completed, this action is not allowed!'
                        )
                    cnt_run = [m.strip() for m in (flow.approval_cnt_run or '').split(',') if m.strip()]
                    if method_name in cnt_run and instance and instance.state in ('done', 'refuse'):
                        raise ValidationError(
                            'Approval is already completed, this action is not allowed!'
                        )
                after = [m.strip() for m in (flow.approval_after_cnt_run or '').split(',') if m.strip()]
                if method_name in after:
                    instance = Instance.approval_flow_instance_get(flow.id, model_name, rec.id)
                    if instance and instance.state == 'approvaling':
                        raise ValidationError(
                            'Approval is in progress, this action is not allowed!'
                        )
        return True
