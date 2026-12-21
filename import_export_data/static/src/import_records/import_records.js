/** @odoo-module **/

import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component } from "@odoo/owl";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";

const cogMenuRegistry = registry.category("cogMenu");

export class TemplateImportRecords extends Component {
    static template = "import_export_data.TemplateImportRecords";
    static components = { DropdownItem };

    setup() {
        this.action = useService("action");
    }

    templateImportRecords() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "import.export.wizard",
            views: [[false, "form"]],
            target: "new",
            context: {
                default_model_name: this.env.searchModel.resModel,
            },
        });
    }
}

export const templateImportRecordsItem = {
    Component: TemplateImportRecords,
    groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
    isDisplayed: () => true,
};

cogMenuRegistry.add("template-import-menu", templateImportRecordsItem, { sequence: 3 });
