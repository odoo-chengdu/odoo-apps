/** @odoo-module **/

import {Component, markup, useProps, proxy} from "@odoo/owl";
import {formatDateTime, parseDateTime} from "@web/core/l10n/dates";


export class ApprovalStatusLog extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup();

        this.state = proxy({
            showSummary: true, // 显示摘要
        })
    }

    formatDate(dt) {
        return formatDateTime(parseDateTime(dt))
    }

    markupProposal(proposal){
        return markup(proposal)
    }
}

ApprovalStatusLog.template = 'web_approval.ApprovalStatusLog';

export class ApprovalStatusLogs extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps

}

ApprovalStatusLogs.template = 'web_approval.ApprovalStatusLogs';
ApprovalStatusLogs.components = {ApprovalStatusLog}
