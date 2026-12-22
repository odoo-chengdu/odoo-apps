/** @odoo-module **/

import { kanbanView } from "@web/views/kanban/kanban_view";
import { registry } from "@web/core/registry";


export const ApprovalWaitKanban = {
    ...kanbanView,
    display: {
        controlPanel: {
            'bottom-left': false,
            'bottom-right': false,
            'top-right': false,
        },
    },
};

registry.category("views").add("approval_wait_kanban", ApprovalWaitKanban);


