import { _t } from "@web/core/l10n/translation";
/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";
import { useChildRef, useService } from "@web/core/utils/hooks";

import { Component, onWillStart, useState } from "@odoo/owl";

export class AuthorityRoleUsersDialog extends Component {
    static template = "maidoo_access_control.AuthorityRoleUsersDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        roleId: Number,
        roleName: String,
    };

    setup() {
        this.modalRef = useChildRef();
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.env.dialogData.dismiss = () => this.props.close();
        this.state = useState({
            search: "",
            users: [],
            selectedIds: [],
            loading: false,
            saving: false,
        });
        onWillStart(async () => {
            await this.loadSelectedIds();
            await this.loadUsers();
        });
    }

    async loadSelectedIds() {
        const [rec] = await this.orm.read("openerphk.authority", [this.props.roleId], ["user_ids"]);
        const adminIds = await this.orm.search("res.users", [["login", "=", "admin"]]);
        const blocked = new Set(adminIds || []);
        this.state.selectedIds = (rec?.user_ids || []).filter((id) => !blocked.has(id));
    }

    async loadUsers() {
        this.state.loading = true;
        try {
            const q = (this.state.search || "").trim();
            const domain = [
                ["active", "=", true],
                ["share", "=", false],
                ["login", "!=", "admin"],
            ];
            if (q) {
                domain.push("|", ["name", "ilike", q], ["login", "ilike", q]);
            }
            this.state.users = await this.orm.searchRead(
                "res.users",
                domain,
                ["name", "login"],
                { limit: 120, order: "name" }
            );
        } finally {
            this.state.loading = false;
        }
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    async onSearchKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            await this.loadUsers();
        }
    }

    isChecked(userId) {
        return this.state.selectedIds.some((id) => id == userId);
    }

    toggleUser(userId, ev) {
        ev.stopPropagation();
        if (this.isChecked(userId)) {
            this.state.selectedIds = this.state.selectedIds.filter((id) => id != userId);
        } else {
            this.state.selectedIds = [...this.state.selectedIds, userId];
        }
    }

    async onSave() {
        this.state.saving = true;
        try {
            await this.orm.write("openerphk.authority", [this.props.roleId], {
                user_ids: [[6, 0, this.state.selectedIds]],
            });
            this.notification.add(_t("User assignments saved."), { type: "success" });
            this.props.close();
        } finally {
            this.state.saving = false;
        }
    }
}
