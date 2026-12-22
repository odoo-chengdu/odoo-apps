/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useChildRef, useService } from "@web/core/utils/hooks";

import { Component, useState } from "@odoo/owl";

export class AuthorityRoleCreateDialog extends Component {
    static template = "maidoo_access_control.AuthorityRoleCreateDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        parentOptions: { type: Array },
        defaultParentId: { type: [Number, Boolean], optional: true },
        onCreated: Function,
    };

    setup() {
        this.modalRef = useChildRef();
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.env.dialogData.dismiss = () => this.props.close();
        this.state = useState({
            name: "",
            parentId: this.props.defaultParentId || false,
            saving: false,
        });
    }

    onParentChange(ev) {
        const v = ev.target.value;
        this.state.parentId = v === "" ? false : Number(v);
    }

    onNameInput(ev) {
        this.state.name = ev.target.value;
    }

    async onSave() {
        const name = this.state.name.trim();
        if (!name) {
            this.notification.add(_t("Please enter a role name."), { type: "danger" });
            return;
        }
        this.state.saving = true;
        try {
            const res = await this.orm.call(
                "openerphk.authority",
                "create_role_for_menu_panel",
                [],
                { name, parent_id: this.state.parentId || false }
            );
            await this.props.onCreated(res);
            this.notification.add(_t("Role created."), { type: "success" });
            this.props.close();
        } finally {
            this.state.saving = false;
        }
    }
}
