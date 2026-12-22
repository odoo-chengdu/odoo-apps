/** @odoo-module **/
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Component, useState } from "@odoo/owl";

class ApprovalStatusListField extends Component {
    static template = "web_approval.ApprovalStatusListField";
    static props = { ...standardFieldProps };

    setup() {
        this.state = useState({ showTooltip: false, x: 0, y: 0 });
        this._hideTimer = null;
    }

    get statusInfo() {
        const val = this.props.record.data.x_approval_state;
        const labels = {
            draft: "To be submitted", approvaling: "In Approval",
            done: "Done", cancel: "Cancelled", refuse: "Rejected",
        };
        const css = {
            draft: "text-muted", approvaling: "text-primary fw-bold",
            done: "text-success", cancel: "text-warning", refuse: "text-danger",
        };
        return { label: labels[val] || val || "", className: css[val] || "" };
    }

    get stepsDetail() {
        const s = this.props.record.data.x_approval_status;
        return (s && s.stepsDetail) ? s.stepsDetail : [];
    }

    show(ev) {
        clearTimeout(this._hideTimer);
        const td = ev.target.closest("td");
        if (!td) return;
        const r = td.getBoundingClientRect();
        const tw = 260, th = 280;
        let x = r.left;
        if (x + tw > window.innerWidth - 8) x = window.innerWidth - tw - 8;
        if (x < 8) x = 8;
        let y = r.bottom + 4;
        if (y + th > window.innerHeight - 8) y = r.top - th - 4;
        this.state.showTooltip = true;
        this.state.x = x;
        this.state.y = y;
    }

    startHide() {
        this._hideTimer = setTimeout(() => { this.state.showTooltip = false; }, 200);
    }

    cancelHide() { clearTimeout(this._hideTimer); }

    stepColor(state) {
        return state === 'active' ? '#007bff'
            : state === 'pass' ? '#28a745'
            : state === 'refuse' ? '#dc3545'
            : '#adb5bd';
    }
}

export const approvalStatusListField = {
    component: ApprovalStatusListField,
    supportedTypes: ["char", "selection"],
};

registry.category("fields").add("approval_status_list", approvalStatusListField);
