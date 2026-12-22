/** @odoo-module **/

import { Component, onMounted, onPatched, useRef } from "@odoo/owl";
import {formatDateTime, parseDateTime} from "@web/core/l10n/dates";

export class ApprovalStatusLayer extends Component {
    setup() {
        super.setup();

        this.popoverRef = useRef('popover')
        this.arrowRef = useRef('arrow')

        onMounted(this._computeArrowPosition)
        onPatched(this._computeArrowPosition)
    }

    _computeArrowPosition() {
        const popoverHeight = this.popoverRef.el.getBoundingClientRect().height;
        // const arrowHeight = this.arrowRef.el.getBoundingClientRect().height;
        const borderHeight = 12;  // 箭头上下边框宽度

        this.arrowRef.el.style.top = `${(popoverHeight - borderHeight) / 2}px`
    }

    formatDate(dt) {
        return formatDateTime(parseDateTime(dt))
    }
}

ApprovalStatusLayer.template = 'web_approval.ApprovalStatusLayer';
ApprovalStatusLayer.props = {
    layer: {type: Object, optional: true}
}


export class ApprovalStatusLayers extends Component {

}

ApprovalStatusLayers.template = 'web_approval.ApprovalStatusLayers';
ApprovalStatusLayers.props = {
    layers: {type: Array, optional: true}
}

ApprovalStatusLayers.components = {ApprovalStatusLayer}