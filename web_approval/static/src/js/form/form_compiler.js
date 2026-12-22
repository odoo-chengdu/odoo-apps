/** @odoo-module **/

import {FormCompiler} from '@web/views/form/form_compiler';
import {patch} from "@web/core/utils/patch";
import {append, createElement,} from "@web/core/utils/xml";
import {ApprovalStatus} from "./approval_status/approval_status";


patch(FormCompiler.prototype, {

    setup(){
        super.setup(...arguments);

        this.compilers.push(
            { selector: "button_approval", fn: this.compileApprovalButton },
            { selector: "div[name=approval_status]", fn: this.compileApprovalStatus },
        );
    },

    compileApprovalStatus(el){
        const approvalStatus = createElement('ApprovalStatus')
        approvalStatus.setAttribute('initInstanceId', '__comp__.props.record.data.x_approval_status.initInstanceId')
        approvalStatus.setAttribute('approvalInstances', '__comp__.props.record.data.x_approval_status.approvalInstances')
        approvalStatus.setAttribute('t-if', '__comp__.showApprovalStatus')
        return approvalStatus
    },

    compileApprovalButton(el, params){
        const invisibleField = el.getAttribute('invisibleField')
        el.removeAttribute('invisibleField')
        const labelField = el.getAttribute('labelField')
        el.removeAttribute('labelField')

        const compiled = this.compileButton(el, params);
        compiled.setAttribute('tag', 'button')
        compiled.setAttribute('t-if', `__comp__.approvalButtonInvisible(__comp__.props.record, '${invisibleField}')`)


        const contentSlot = createElement("t");
        contentSlot.setAttribute("t-set-slot", "contents");
        append(compiled, contentSlot);

        const span = createElement('span')
        span.setAttribute('t-esc', `__comp__.props.record.data.x_approval_status.${labelField}`)
        append(contentSlot, span);

        return compiled
    },

})