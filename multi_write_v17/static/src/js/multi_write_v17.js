/** @odoo-module **/

import { ListController } from "@web/views/list/list_controller";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

/**
 * Batch modify selected list records in one form dialog.
 * Technical name kept as multi_write_v17; supports Odoo 18/19/20.
 */
patch(ListController.prototype, {
    async multiEditRecords() {
        // Odoo 18 exposes getSelectedResIds(); 19/20 use model.root.getResIds(true).
        let selectIDs = [];
        if (typeof this.getSelectedResIds === "function") {
            selectIDs = await this.getSelectedResIds();
        } else if (this.model?.root?.getResIds) {
            selectIDs = await this.model.root.getResIds(true);
        }
        if (!selectIDs.length) {
            return;
        }
        const context = { ...(this.props.context || {}) };
        context.multi_write = true;
        context.multi_write_ids = selectIDs;
        context.multi_write_model = this.model.root.resModel;
        const action = this.actionService || this.env.services.action;
        await action.doAction(
            {
                type: "ir.actions.act_window",
                res_model: this.model.root.resModel,
                views: [[false, "form"]],
                res_id: selectIDs[0],
                target: "new",
                context,
            },
            {
                onClose: async () => {
                    await this.model.load();
                },
            }
        );
    },

    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        return {
            ...items,
            multiEdit: {
                isAvailable: () => Boolean(this.activeActions?.edit),
                sequence: 15,
                icon: "fa fa-edit",
                description: _t("Batch Modify"),
                callback: () => this.multiEditRecords(),
            },
        };
    },
});
