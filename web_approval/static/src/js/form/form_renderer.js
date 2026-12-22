/** @odoo-module **/

import {FormRenderer} from '@web/views/form/form_renderer';
import {patch} from "@web/core/utils/patch";
import {ApprovalStatus} from './approval_status/approval_status';


patch(FormRenderer.prototype, {
    approvalButtonInvisible(record, fieldName) {
//        const status = record.data.x_approval_status;
//        if (!status) {
//            return true;
//        }
//        return status[fieldName];
        return record.data.x_approval_status[fieldName];
    },

})
Object.defineProperty(FormRenderer.prototype, 'showApprovalStatus', {
    get: function (){
        const {x_approval_status} = this.props.record.data;

        return x_approval_status && x_approval_status.approvalInstances.length > 0
    }
})

Object.assign(FormRenderer.components, {
    ApprovalStatus
})