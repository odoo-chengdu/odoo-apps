/** @odoo-module **/

import { registry } from "@web/core/registry";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";  // Odoo 20

import { Component, onWillStart, proxy, useProps } from "@odoo/owl";  // Odoo 20 / Owl 3

import { AuthorityFieldPermissionPanel } from "../authority_menu/authority_field_permission_panel";
import { AuthorityMenuPermissionPanel } from "../authority_menu/authority_menu_permission_panel";
import { AuthorityRecordPermissionPanel } from "../authority_menu/authority_record_permission_panel";
import { AuthorityRoleUsersDialog } from "./authority_role_users_dialog";

function buildRoleStructures(records) {
    const byParent = new Map();
    byParent.set(false, []);
    for (const r of records || []) {
        const pid = !r.parent_id ? false : r.parent_id[0];
        if (!byParent.has(pid)) {
            byParent.set(pid, []);
        }
        byParent.get(pid).push({ id: r.id, name: r.name || "", parent_id: pid });
    }
    for (const arr of byParent.values()) {
        arr.sort((a, b) => String(a.name).localeCompare(String(b.name), "zh-CN"));
    }

    const flatRows = [];
    function walk(pid, depth) {
        for (const n of byParent.get(pid) || []) {
            flatRows.push({ ...n, depth });
            walk(n.id, depth + 1);
        }
    }
    walk(false, 0);

    function tree(pid) {
        return (byParent.get(pid) || []).map((n) => ({
            ...n,
            children: tree(n.id),
        }));
    }

    return {
        flatRows,
        treeRows: tree(false),
    };
}

export class AuthorityRoleMenuAction extends Component {
    static template = "maidoo_access_control.AuthorityRoleMenuAction";
    static components = {
        Layout,
        AuthorityMenuPermissionPanel,
        AuthorityFieldPermissionPanel,
        AuthorityRecordPermissionPanel,
    };
    props = useProps({ ...standardActionServiceProps });

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = proxy({
            roleRows: [],
            roleTreeRows: [],
            selectedRoleId: null,
            activeTab: "menu",
            collapsed: {},
            createForm: {
                parentId: null,
                name: "",
                saving: false,
            },
        });

        const title = this.props.action?.name || _t("Role Menu Permissions");
        this.env.config.setDisplayName(title);

        onWillStart(async () => {
            await this.reloadRoles();
        });
    }

    get display() {
        return { controlPanel: {} };
    }

    async reloadRoles() {
        const recs = await this.orm.searchRead("openerphk.authority", [], ["name", "parent_id"], {
            order: "name",
        });
        const structures = buildRoleStructures(recs);
        this.state.roleRows = structures.flatRows;
        this.state.roleTreeRows = structures.treeRows;
        if (this.state.roleRows.length && this.state.selectedRoleId == null) {
            this.state.selectedRoleId = this.state.roleRows[0].id;
        }
        if (
            this.state.selectedRoleId &&
            !this.state.roleRows.some((r) => r.id === this.state.selectedRoleId)
        ) {
            this.state.selectedRoleId = this.state.roleRows.length ? this.state.roleRows[0].id : null;
        }
    }

    selectRole(roleId) {
        this.state.selectedRoleId = roleId;
    }

    setActiveTab(tab) {
        if (tab === "field" || tab === "record") {
            this.state.activeTab = tab;
        } else {
            this.state.activeTab = "menu";
        }
    }

    tabClass(tab) {
        const base = "o_openerphk_role_tab";
        return this.state.activeTab === tab ? `${base} active` : base;
    }

    startInlineCreate(parentId = false, ev = null) {
        if (ev) {
            ev.stopPropagation();
        }
        this.state.createForm.parentId = parentId === false ? false : parentId;
        this.state.createForm.name = "";
        if (parentId) {
            this.state.collapsed[parentId] = false;
        }
    }

    cancelInlineCreate(ev = null) {
        if (ev) {
            ev.stopPropagation();
        }
        this.state.createForm.parentId = null;
        this.state.createForm.name = "";
        this.state.createForm.saving = false;
    }

    isInlineCreateAt(parentId) {
        return this.state.createForm.parentId === parentId;
    }

    onInlineCreateNameInput(ev) {
        this.state.createForm.name = ev.target.value;
    }

    async submitInlineCreate(ev) {
        ev.stopPropagation();
        const name = (this.state.createForm.name || "").trim();
        if (!name) {
            this.notification.add(_t("Please enter a role name."), { type: "warning" });
            return;
        }
        this.state.createForm.saving = true;
        try {
            const rec = await this.orm.call(
                "openerphk.authority",
                "create_role_for_menu_panel",
                [],
                { name, parent_id: this.state.createForm.parentId || false }
            );
            await this.reloadRoles();
            this.state.selectedRoleId = rec.id;
            this.cancelInlineCreate();
        } finally {
            this.state.createForm.saving = false;
        }
    }

    onInlineCreateKeydown(ev) {
        if (ev.key === "Enter") {
            void this.submitInlineCreate(ev);
        } else if (ev.key === "Escape") {
            this.cancelInlineCreate(ev);
        }
    }

    openCreateChildRole(node, ev) {
        this.startInlineCreate(node.id, ev);
    }

    openCreateRootRole() {
        this.startInlineCreate(false);
    }

    async openRoleUsers(node, ev) {
        ev.stopPropagation();
        this.dialog.add(AuthorityRoleUsersDialog, {
            roleId: node.id,
            roleName: node.name,
        });
    }

    removeRole(node, ev) {
        ev.stopPropagation();
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete Role"),
            body: _t('Delete role "%s"?', node.name),
            confirmLabel: _t("Delete"),
            confirmClass: "btn-danger",
            cancelLabel: _t("Cancel"),
            confirm: async () => {
                await this.orm.unlink("openerphk.authority", [node.id]);
                if (this.state.selectedRoleId === node.id) {
                    this.state.selectedRoleId = null;
                }
                await this.reloadRoles();
            },
        });
    }

    treeNodeClass(node) {
        const base = "o_openerphk_role_tree_node px-2 py-1 rounded";
        return this.state.selectedRoleId === node.id
            ? `${base} o_openerphk_role_tree_node_active`
            : base;
    }

    hasChildren(node) {
        return Boolean(node.children && node.children.length);
    }

    isCollapsed(nodeId) {
        return Boolean(this.state.collapsed[nodeId]);
    }

    toggleNode(nodeId, ev) {
        ev.stopPropagation();
        this.state.collapsed[nodeId] = !this.state.collapsed[nodeId];
    }
}

registry.category("actions").add("openerphk_authority_role_menu", AuthorityRoleMenuAction);
