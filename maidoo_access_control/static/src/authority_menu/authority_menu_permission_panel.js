import { _t } from "@web/core/l10n/translation";
/** @odoo-module **/

import { useService } from "@web/core/utils/hooks";

import { Component, useState, onWillStart, onWillUpdateProps } from "@odoo/owl";

function buildParentMap(allMenuFlat) {
    const m = new Map();
    for (const n of allMenuFlat || []) {
        if (!n || n.id === "root") {
            continue;
        }
        const pid = n.pId === false || n.pId === undefined ? "root" : n.pId;
        const pkey = pid === "root" ? "root" : String(pid);
        if (!m.has(pkey)) {
            m.set(pkey, []);
        }
        m.get(pkey).push({ id: n.id, name: n.name });
    }
    return m;
}

function childrenOf(byParent, parentId) {
    const key = parentId === "root" ? "root" : String(parentId);
    return byParent.get(key) || [];
}

function hasChildren(byParent, id) {
    return (byParent.get(String(id)) || []).length > 0;
}

function collectSelfAndDescendantIds(byParent, rootId) {
    const ids = [];
    function walk(id) {
        ids.push(id);
        for (const child of byParent.get(String(id)) || []) {
            walk(child.id);
        }
    }
    walk(rootId);
    return ids;
}

function buildMergedTableGroups(byParent) {
    const groups = [];
    for (const l1 of childrenOf(byParent, "root")) {
        const l2rows = [];
        for (const l2 of childrenOf(byParent, l1.id)) {
            const l3items = childrenOf(byParent, l2.id).map((n) => ({
                id: n.id,
                name: n.name,
            }));
            l2rows.push({ l2, l3items });
        }
        if (l2rows.length === 0) {
            l2rows.push({ l2: null, l3items: [] });
        }
        groups.push({
            l1,
            l2rows,
            rowSpan: l2rows.length,
        });
    }
    return groups;
}

function filterMergedTableGroups(groups, searchRaw) {
    const q = (searchRaw || "").trim().toLowerCase();
    if (!q) {
        return groups;
    }
    const match = (s) => String(s || "").toLowerCase().includes(q);

    return groups
        .map((g) => {
            const l1m = match(g.l1.name);
            const l2rows = g.l2rows
                .map((row) => {
                    if (!row.l2) {
                        return l1m ? row : null;
                    }
                    const l2m = match(row.l2.name);
                    let items = row.l3items;
                    if (!l1m && !l2m) {
                        items = row.l3items.filter((it) => match(it.name));
                        if (items.length === 0) {
                            return null;
                        }
                    }
                    return { l2: row.l2, l3items: items };
                })
                .filter(Boolean);
            if (l2rows.length === 0) {
                return null;
            }
            return {
                l1: g.l1,
                l2rows,
                rowSpan: l2rows.length,
            };
        })
        .filter(Boolean);
}

function flattenMenuSubtree(byParent, parentId) {
    const rows = [];
    function walk(pid, depth) {
        for (const n of byParent.get(String(pid)) || []) {
            const ch = byParent.get(String(n.id)) || [];
            const hasCh = ch.length > 0;
            rows.push({
                id: n.id,
                name: n.name,
                depth,
                isLeaf: !hasCh,
                hasChildren: hasCh,
            });
            if (hasCh) {
                walk(n.id, depth + 1);
            }
        }
    }
    walk(parentId, 0);
    return rows;
}

/**
 * 可复用：表单字段（传 record + fieldName + x2ManyOperations）或独立页面（传 authorityId）。
 */
export class AuthorityMenuPermissionPanel extends Component {
    static template = "maidoo_access_control.AuthorityMenuPermissionPanel";
    static props = {
        /** 独立模式：当前角色 id */
        authorityId: { type: Number, optional: true },
        readonly: { type: Boolean, optional: true },
        /** 表单模式 */
        record: { type: Object, optional: true },
        fieldName: { type: String, optional: true },
        resModel: { type: String, optional: true },
        x2ManyOperations: { type: Object, optional: true },
        /** form：显示说明；standalone：Client Action 右侧精简 */
        variant: { type: String, optional: true },
    };

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.menuByParent = new Map();
        this._tableGroups = [];

        this.state = useState({
            search: "",
            syncingAllButtons: false,
            standaloneMenuIds: [],
            subAuthMenuId: null,
            subAuthButtons: [],
            subAuthButtonKeys: [],
            subAuth: {
                name: "",
                openerphk_write: false,
                openerphk_create: false,
                openerphk_delete: false,
                openerphk_export: false,
            },
            subAuthRevision: 0,
            deepTree: {
                open: false,
                title: "",
                rows: [],
            },
        });

        onWillStart(async () => {
            await this.loadMenuStructure(this.props);
            if (!this.isFormMode(this.props)) {
                await this.refreshStandaloneMenuIds(this.props);
            }
        });

        onWillUpdateProps(async (next) => {
            const nid = this.effectiveResId(next);
            const oid = this.effectiveResId(this.props);
            if (nid !== oid) {
                await this.loadMenuStructure(next);
                if (!this.isFormMode(next)) {
                    await this.refreshStandaloneMenuIds(next);
                }
            }
        });
    }

    isFormMode(props = this.props) {
        return Boolean(props.x2ManyOperations && props.record && props.fieldName);
    }

    effectiveResId(props = this.props) {
        return props.record?.resId ?? props.authorityId ?? false;
    }

    effectiveModel(props = this.props) {
        return props.record?.resModel ?? props.resModel ?? "openerphk.authority";
    }

    get showHelpBlock() {
        return this.props.variant !== "standalone";
    }

    /**
     * 子权限弹窗内「模型视图按钮」分组：打印、操作（绑定动作）、Tree、Kanban、Form，其余进「其他」。
     * 同一按钮若同时出现在多种视图类型中，会在对应分组各出现一次（同一 permission_key，勾选状态一致）。
     */
    get subAuthButtonSections() {
        const buttons = this.state.subAuthButtons || [];
        const print = [];
        const actionBind = [];
        const tree = [];
        const kanban = [];
        const form = [];
        const other = [];
        for (const btn of buttons) {
            const pk = String(btn.permission_key || "");
            if (pk.startsWith("binding:ir.actions.report:")) {
                print.push(btn);
                continue;
            }
            if (
                pk.startsWith("binding:ir.actions.act_window:") ||
                pk.startsWith("binding:ir.actions.server:")
            ) {
                actionBind.push(btn);
                continue;
            }
            const types = String(btn.view_type || "")
                .split(",")
                .map((s) => s.trim().toLowerCase())
                .filter(Boolean);
            let placed = false;
            if (types.includes("tree") || types.includes("list")) {
                tree.push(btn);
                placed = true;
            }
            if (types.includes("kanban")) {
                kanban.push(btn);
                placed = true;
            }
            if (types.includes("form")) {
                form.push(btn);
                placed = true;
            }
            if (!placed) {
                other.push(btn);
            }
        }
        const sections = [];
        if (print.length) {
            sections.push({
                id: "print",
                title: _t("Print"),
                subtitle: _t("Reports bound to the model"),
                items: print,
            });
        }
        if (actionBind.length) {
            sections.push({
                id: "action",
                title: _t("Actions"),
                subtitle: _t("Window / server actions"),
                items: actionBind,
            });
        }
        if (tree.length) {
            sections.push({
                id: "list",
                title: "List",
                subtitle: _t("Buttons in list views"),
                items: tree,
            });
        }
        if (kanban.length) {
            sections.push({
                id: "kanban",
                title: "Kanban",
                subtitle: _t("Buttons in kanban views"),
                items: kanban,
            });
        }
        if (form.length) {
            sections.push({
                id: "form",
                title: "Form",
                subtitle: _t("Buttons in form views"),
                items: form,
            });
        }
        if (other.length) {
            sections.push({
                id: "other",
                title: _t("Other"),
                subtitle: _t("Other views or unmarked types"),
                items: other,
            });
        }
        return sections;
    }

    async loadMenuStructure(props = this.props) {
        const resId = this.effectiveResId(props);
        const model = this.effectiveModel(props);
        if (!resId) {
            this.menuByParent = new Map();
            this._tableGroups = [];
            return;
        }
        const res = await this.orm.call(model, "get_menu_tree", [resId]);
        this.menuByParent = buildParentMap(res.all_menu || []);
        this._tableGroups = buildMergedTableGroups(this.menuByParent);
    }

    async refreshStandaloneMenuIds(props = this.props) {
        const id = this.effectiveResId(props);
        if (!id) {
            this.state.standaloneMenuIds = [];
            return;
        }
        const [rec] = await this.orm.read("openerphk.authority", [id], ["menu_ids"]);
        this.state.standaloneMenuIds = rec.menu_ids || [];
    }

    get mergedTableGroups() {
        return filterMergedTableGroups(this._tableGroups, this.state.search);
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    async onSyncAllModelButtons(ev) {
        ev?.stopPropagation?.();
        if (this.state.syncingAllButtons) {
            return;
        }
        this.state.syncingAllButtons = true;
        try {
            const stats = await this.orm.call(
                "openerphk.authority",
                "sync_all_model_button_registry",
                []
            );
            const modelCount = stats?.model_count ?? 0;
            const buttonCount = stats?.button_count ?? 0;
            this.notification.add(
                `已为 ${modelCount} 个模型生成/更新按钮权限目录（共 ${buttonCount} 个按钮项）。`,
                { title: "同步完成", type: "success" }
            );
            if (this.state.subAuthMenuId) {
                await this.openSubAuth({
                    id: this.state.subAuthMenuId,
                    name: this.state.subAuth.name,
                });
            }
        } catch (e) {
            console.error("[maidoo_access_control] sync all model buttons failed", e);
            this.notification.add("同步模型按钮失败，请查看服务器日志或联系管理员。", {
                type: "danger",
            });
        } finally {
            this.state.syncingAllButtons = false;
        }
    }

    stopClickPropagation(ev) {
        ev.stopPropagation();
    }

    onDeepOverlayClick(ev) {
        if (ev.target === ev.currentTarget) {
            this.closeDeepTree();
        }
    }

    onSubAuthOverlayClick(ev) {
        if (ev.target === ev.currentTarget) {
            this.closeSubAuth();
        }
    }

    deepRowPaddingStyle(row) {
        return `padding-left:${8 + row.depth * 16}px`;
    }

    async onSubToggleWriteClick(ev) {
        ev.preventDefault();
        await this.onSubToggle("openerphk_write");
    }
    async onSubToggleCreateClick(ev) {
        ev.preventDefault();
        await this.onSubToggle("openerphk_create");
    }
    async onSubToggleDeleteClick(ev) {
        ev.preventDefault();
        await this.onSubToggle("openerphk_delete");
    }
    async onSubToggleExportClick(ev) {
        ev.preventDefault();
        await this.onSubToggle("openerphk_export");
    }

    openSubAuthForMenuItem(item) {
        void this.openSubAuth({ id: item.id, name: item.name });
    }

    openSubAuthFromDeepRow(row) {
        // 从下级树进入子权限时，先关闭下级弹窗，确保子权限在最上层显示
        this.closeDeepTree();
        void this.openSubAuth({ id: row.id, name: row.name });
    }

    onMenuNameClick(item, ev) {
        ev.stopPropagation();
        if (this.menuHasChildren(item.id)) {
            this.openDeepTree(item);
            return;
        }
        void this.openSubAuthForMenuItem(item);
    }

    onDeepRowNameClick(row, ev) {
        ev.stopPropagation();
        if (row.hasChildren) {
            this.openDeepTree({ id: row.id, name: row.name });
            return;
        }
        void this.openSubAuthFromDeepRow(row);
    }

    isMenuSelected(menuId) {
        if (this.isFormMode()) {
            const rel = this.props.record.data[this.props.fieldName];
            if (!rel || !rel.records) {
                return false;
            }
            return rel.records.some((r) => r.resId == menuId);
        }
        return this.state.standaloneMenuIds.some((id) => id == menuId);
    }

    getMenuNameById(menuId) {
        for (const children of this.menuByParent.values()) {
            const item = (children || []).find((n) => n.id == menuId);
            if (item) {
                return item.name || "";
            }
        }
        return "";
    }

    getAllMenuIds() {
        const ids = [];
        for (const children of this.menuByParent.values()) {
            for (const item of children || []) {
                ids.push(Number(item.id));
            }
        }
        return [...new Set(ids)];
    }

    async syncSubAuthorityForMenus(menuIds, checked) {
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        if (!resId || !menuIds?.length) {
            return;
        }
        await this.orm.call(model, "sync_sub_authority_for_menu_ids", [
            resId,
            menuIds,
            !!checked,
        ]);
        if (this.state.subAuthMenuId) {
            const openId = Number(this.state.subAuthMenuId);
            const scope = new Set(menuIds.map((id) => Number(id)));
            if (scope.has(openId)) {
                const res = await this.orm.call(model, "toggle_all_sub_authority", [
                    resId,
                    openId,
                    !!checked,
                ]);
                this.applySubAuthFromServer(res, res.buttons || []);
            }
        }
    }

    async onToggleMenu(menuId, ev) {
        if (this.props.readonly) {
            return;
        }
        ev.stopPropagation();
        const checked = ev.target.checked;
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        const targetIds = collectSelfAndDescendantIds(this.menuByParent, menuId);

        if (this.isFormMode()) {
            const ops = this.props.x2ManyOperations;
            if (checked) {
                const rel = this.props.record.data[this.props.fieldName];
                const existing = new Set((rel?.records || []).map((r) => Number(r.resId)));
                for (const id of targetIds) {
                    if (!existing.has(Number(id))) {
                        await ops.saveRecord([id]);
                    }
                }
            } else {
                const rel = this.props.record.data[this.props.fieldName];
                for (const id of targetIds) {
                    const record = rel.records.find((r) => r.resId == id);
                    if (record) {
                        await ops.removeRecord(record);
                    }
                }
            }
        } else {
            if (!resId) {
                return;
            }
            const selected = new Set((this.state.standaloneMenuIds || []).map((id) => Number(id)));
            if (checked) {
                for (const id of targetIds) {
                    selected.add(Number(id));
                }
            } else {
                for (const id of targetIds) {
                    selected.delete(Number(id));
                }
            }
            await this.orm.write(model, [resId], { menu_ids: [[6, 0, [...selected]]] });
            await this.refreshStandaloneMenuIds();
        }

        await this.syncSubAuthorityForMenus(targetIds, checked);

        if (!checked && targetIds.some((id) => id == this.state.subAuthMenuId)) {
            this.state.subAuthMenuId = null;
        }
        if (checked && !this.menuHasChildren(menuId)) {
            await this.openSubAuth({ id: menuId, name: this.getMenuNameById(menuId) });
        }
    }

    applySubAuthFromServer(res, buttons) {
        this.state.subAuth.openerphk_write = !!res.openerphk_write;
        this.state.subAuth.openerphk_create = !!res.openerphk_create;
        this.state.subAuth.openerphk_delete = !!res.openerphk_delete;
        this.state.subAuth.openerphk_export = !!res.openerphk_export;
        const catalogKeys = (buttons || [])
            .map((b) => b.permission_key)
            .filter(Boolean);
        let keys;
        if (res.checked === true) {
            keys = catalogKeys.length ? catalogKeys : res.openerphk_button_keys || [];
        } else if (res.checked === false) {
            keys = [];
        } else if (res.button_keys_configured) {
            keys = res.openerphk_button_keys || [];
        } else {
            keys = catalogKeys;
        }
        this.state.subAuthButtonKeys = [...keys];
        this.state.subAuthButtons = (buttons || []).map((b) => ({
            ...b,
            checked: keys.includes(b.permission_key),
        }));
        this.state.subAuthRevision += 1;
    }

    async openSubAuth(item) {
        if (this.menuHasChildren(item.id)) {
            return;
        }
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        this.state.subAuthMenuId = item.id;
        this.state.subAuth.name = item.name;
        const res = await this.orm.call(model, "get_click_menu_authority", [resId, item.id]);
        const allButtons = await this.orm.call(model, "get_menu_view_buttons", [resId, item.id]);
        if (!allButtons.length) {
            this.notification.add(
                "该模型尚未生成按钮权限目录，请先点「一键获取模型按钮」或保存对应视图。",
                { type: "warning" }
            );
        }
        this.applySubAuthFromServer(res, allButtons);
    }

    closeSubAuth() {
        this.state.subAuthMenuId = null;
        this.state.subAuthButtons = [];
        this.state.subAuthButtonKeys = [];
    }

    isSubButtonChecked(permissionKey) {
        return this.state.subAuthButtonKeys.includes(permissionKey);
    }

    async onToggleSubButton(permissionKey, ev) {
        ev.stopPropagation();
        if (this.props.readonly || !this.state.subAuthMenuId) {
            return;
        }
        const exists = this.state.subAuthButtonKeys.includes(permissionKey);
        if (exists) {
            this.state.subAuthButtonKeys = this.state.subAuthButtonKeys.filter((k) => k !== permissionKey);
        } else {
            this.state.subAuthButtonKeys = [...this.state.subAuthButtonKeys, permissionKey];
        }
        this.state.subAuthButtons = this.state.subAuthButtons.map((b) => ({
            ...b,
            checked: this.state.subAuthButtonKeys.includes(b.permission_key),
        }));
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        await this.orm.call(model, "update_sub_authority_buttons", [
            resId,
            this.state.subAuthMenuId,
            this.state.subAuthButtonKeys,
        ]);
    }

    async onToggleAllMenus(checked) {
        if (this.props.readonly) {
            return;
        }
        const allIds = this.getAllMenuIds();
        if (this.isFormMode()) {
            const ops = this.props.x2ManyOperations;
            const rel = this.props.record.data[this.props.fieldName];
            if (checked) {
                const existing = new Set((rel?.records || []).map((r) => Number(r.resId)));
                for (const id of allIds) {
                    if (!existing.has(Number(id))) {
                        await ops.saveRecord([id]);
                    }
                }
            } else {
                for (const id of allIds) {
                    const record = rel.records.find((r) => r.resId == id);
                    if (record) {
                        await ops.removeRecord(record);
                    }
                }
                this.closeSubAuth();
            }
            await this.syncSubAuthorityForMenus(allIds, checked);
            return;
        }
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        if (!resId) {
            return;
        }
        const ids = checked ? allIds : [];
        await this.orm.write(model, [resId], { menu_ids: [[6, 0, ids]] });
        await this.refreshStandaloneMenuIds();
        await this.syncSubAuthorityForMenus(allIds, checked);
        if (!checked) {
            this.closeSubAuth();
        }
    }

    async onToggleAllSubAuth(checked) {
        if (this.props.readonly || !this.state.subAuthMenuId) {
            return;
        }
        const menuId = this.state.subAuthMenuId;
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        const res = await this.orm.call(model, "toggle_all_sub_authority", [
            resId,
            menuId,
            !!checked,
        ]);
        this.applySubAuthFromServer(res, res.buttons || []);
        if (checked && !(res.buttons || []).length) {
            this.notification.add(
                "增删改已勾选；视图按钮目录为空，请先「一键获取模型按钮」。",
                { type: "warning" }
            );
        }
    }

    async onSubToggle(key) {
        if (this.props.readonly) {
            return;
        }
        const menuId = this.state.subAuthMenuId;
        if (!menuId) {
            return;
        }
        const next = !this.state.subAuth[key];
        this.state.subAuth[key] = next;
        const write_data = { [key]: next };
        const mid = typeof menuId === "number" ? menuId : parseInt(String(menuId), 10);
        const resId = this.effectiveResId();
        const model = this.effectiveModel();
        const ok = await this.orm.call(model, "update_sub_authority", [resId, mid, write_data]);
        if (ok) {
            this.notification.add("子权限已更新。", { type: "success" });
        } else {
            this.state.subAuth[key] = !next;
            this.notification.add("子权限更新失败，请刷新后重试。", { type: "danger" });
        }
    }

    openDeepTree(item) {
        if (!hasChildren(this.menuByParent, item.id)) {
            return;
        }
        this.state.deepTree.open = true;
        this.state.deepTree.title = `下级菜单 — ${item.name}`;
        this.state.deepTree.rows = flattenMenuSubtree(this.menuByParent, item.id);
    }

    closeDeepTree() {
        this.state.deepTree.open = false;
        this.state.deepTree.rows = [];
    }

    menuHasChildren(menuId) {
        return hasChildren(this.menuByParent, menuId);
    }
}
