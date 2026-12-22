/** @odoo-module **/

import {Component, useState, markup} from "@odoo/owl";
import {formatDateTime, parseDateTime} from "@web/core/l10n/dates";


export class ApprovalStatusLog extends Component {
    setup() {
        super.setup();

        this.state = useState({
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
ApprovalStatusLog.props = {
    log: {type: Object, optional: true}
}

export class ApprovalStatusLogs extends Component {

}

ApprovalStatusLogs.template = 'web_approval.ApprovalStatusLogs';
ApprovalStatusLogs.components = {ApprovalStatusLog}
ApprovalStatusLogs.props = {
    logs: {type: Array, optional: true}
}
