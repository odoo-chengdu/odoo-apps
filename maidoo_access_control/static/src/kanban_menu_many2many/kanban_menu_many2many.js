/** @odoo-module **/

import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useX2ManyCrud } from "@web/views/fields/relational_utils";

import { Component, useProps } from "@odoo/owl";  // Odoo 20 / Owl 3

import { AuthorityMenuPermissionPanel } from "../authority_menu/authority_menu_permission_panel";

export class KanbanMenuMany2ManyField extends Component {
    static template = "maidoo_access_control.KanbanMenuMany2ManyField";
    static components = { AuthorityMenuPermissionPanel };
    props = useProps({ ...standardFieldProps });

    setup() {
        super.setup();
        this.operations = useX2ManyCrud(() => this.props.record.data[this.props.name], true);
    }
}

export const kanbanMenuMany2ManyField = {
    component: KanbanMenuMany2ManyField,
    supportedTypes: ["many2many"],
    isEmpty: () => false,
    relatedFields: [{ name: "name", type: "char" }],
};

registry.category("fields").add("kanban_menu_many2many", kanbanMenuMany2ManyField);
