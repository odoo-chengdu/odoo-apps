/** @odoo-module **/

import { FormLabel } from "@web/views/form/form_label";
import { patch } from "@web/core/utils/patch";
import { evaluateBooleanExpr } from "@web/core/py_js/py";

patch(FormLabel.prototype, {
    get isRequired() {
        const required = this.props.fieldInfo?.required;
        if (!required) {
            return false;
        }
        const ctx =
            this.props.record.evalContextWithVirtualIds ||
            this.props.record.evalContext ||
            {};
        return evaluateBooleanExpr(required, ctx);
    },
});
