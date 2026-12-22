/** @odoo-module **/
// 审批方法字段：界面显示中文名称，保存的仍是方法技术名（不改技术标识）。
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Component, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

export const METHOD_LABELS = {
    // 通用
    write: () => _t('Modify'),
    unlink: () => _t('Delete'),
    copy: () => _t('Duplicate'),
    toggle_active: () => _t('Archive/Unarchive'),
    action_archive: () => _t('Archive'),
    action_unarchive: () => _t('Unarchive'),
    message_post: () => _t('Send Message'),
    // 销售订单
    action_confirm: () => _t('Confirm'),
    action_quotation_send: () => _t('Send Quotation'),
    action_cancel: () => _t('Cancel'),
    action_draft: () => _t('Set to Quotation'),
    action_lock: () => _t('Lock'),
    action_unlock: () => _t('Unlock'),
    action_preview_sale_order: () => _t('Preview'),
    // 采购订单
    button_confirm: () => _t('Confirm Order'),
    button_approve: () => _t('Approve Order'),
    button_draft: () => _t('Set to RFQ'),
    button_cancel: () => _t('Cancel'),
    button_done: () => _t('Lock'),
    button_unlock: () => _t('Unlock'),
    action_rfq_send: () => _t('Send RFQ'),
    print_quotation: () => _t('Print'),
};

export function methodLabel(value) {
    if (!value) {
        return '';
    }
    return String(value)
        .split(/[,，]/)
        .map((m) => m.trim())
        .filter((m) => m)
        .map((m) => (METHOD_LABELS[m] ? METHOD_LABELS[m]() : m))
        .join(', ');
}

export class ApprovalMethodField extends Component {
    static template = "web_approval.ApprovalMethodField";
    props = useProps(standardFieldProps);

    get rawValue() {
        return this.props.record.data[this.props.name] || '';
    }

    get label() {
        return methodLabel(this.rawValue);
    }

    get showRaw() {
        // 编辑状态下同时显示技术名，便于核对；只读时只显示中文
        return !this.props.readonly && !!this.rawValue;
    }

    get options() {
        const opts = Object.entries(METHOD_LABELS).map(([value, label]) => ({value, label: label()}));
        const cur = this.rawValue;
        if (cur && !METHOD_LABELS[cur] && !cur.includes(',')) {
            opts.unshift({value: cur, label: cur});
        }
        return opts;
    }

    get selectValue() {
        return this.rawValue;
    }

    onSelect(ev) {
        const v = ev.target.value;
        this.props.record.update({ [this.props.name]: v || false });
    }

    onChange(ev) {
        const v = ev.target.value.trim();
        this.props.record.update({ [this.props.name]: v || false });
    }
}

export const approvalMethodField = {
    component: ApprovalMethodField,
    supportedTypes: ["char"],
};

registry.category("fields").add("approval_method", approvalMethodField);
