/** @odoo-module **/

import { Component, onMounted, onPatched, signal, useProps} from "@odoo/owl";
import {formatDateTime, parseDateTime} from "@web/core/l10n/dates";

export class ApprovalStatusLayer extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup();

        this.popoverRef = signal.ref('popover')
        this.arrowRef = signal.ref('arrow')

        onMounted(this._computeArrowPosition)
        onPatched(this._computeArrowPosition)
    }

    _computeArrowPosition() {
        const popoverHeight = this.popoverRef().getBoundingClientRect().height;
        // const arrowHeight = this.arrowRef().getBoundingClientRect().height;
        const borderHeight = 12;  // 箭头上下边框宽度

        this.arrowRef().style.top = `${(popoverHeight - borderHeight) / 2}px`
    }

    formatDate(dt) {
        return formatDateTime(parseDateTime(dt))
    }
}

ApprovalStatusLayer.template = 'web_approval.ApprovalStatusLayer';


export class ApprovalStatusLayers extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps

}

ApprovalStatusLayers.template = 'web_approval.ApprovalStatusLayers';

ApprovalStatusLayers.components = {ApprovalStatusLayer}