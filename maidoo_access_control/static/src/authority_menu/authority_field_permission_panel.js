/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

import { Component, proxy, t, useProps, onWillStart, onWillUpdateProps } from "@odoo/owl";  // Odoo 20 / Owl 3

function emptyFieldCfg() {
    return { enabled: true, edit: false, hide: false, required: false };
}

function normalizeLoadedCfg(value) {
    if (!value) {
        return null;
    }
    if (typeof value === "string") {
        const legacy = {
            edit: { enabled: true, edit: true, hide: false, required: false },
            read: { enabled: true, edit: false, hide: false, required: false },
            hide: { enabled: true, edit: false, hide: true, required: false },
            required: { enabled: true, edit: true, hide: false, required: true },
        };
        return legacy[value] || null;
    }
    if (typeof value !== "object") {
        return null;
    }
    if (!value.enabled) {
        return null;
    }
    const hide = Boolean(value.hide);
    const required = Boolean(value.required) && !hide;
    return {
        enabled: true,
        edit: Boolean(value.edit),
        hide,
        required,
    };
}

export class AuthorityFieldPermissionPanel extends Component {
    static template = "maidoo_access_control.AuthorityFieldPermissionPanel";
    props = useProps({
        authorityId: t.number(),
        readonly: t.boolean().optional(),
    });

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.labels = {
            filterModels: _t("Filter models"),
            modelSearchPlaceholder: _t("Filter model name or technical name…"),
            searchModels: _t("Search Models"),
            showConfiguredOnly: _t("Show Configured Only"),
            showAllFields: _t("Show All Fields"),
            fieldHint: _t(
                "Enable a field to override native permissions. Edit / Required / Hide can be combined; Hide and Required cannot both be checked. Unenabled fields keep native Odoo permissions."
            ),
            loadingModels: _t("Loading models…"),
            noMatchingModels: _t("No matching models"),
            fieldSearchPlaceholder: _t("Filter field label or technical name…"),
            enableAll: _t("Enable All"),
            allEdit: _t("All Edit"),
            allRequired: _t("All Required"),
            allHide: _t("All Hide"),
            clearAll: _t("Clear All"),
            selectModel: _t("Select a model on the left"),
            loadingFields: _t("Loading fields…"),
            noMatchingFields: _t("No matching fields"),
            field: _t("Field"),
            technicalName: _t("Technical Name"),
            type: _t("Type"),
            enabled: _t("Enabled"),
            edit: _t("Edit"),
            required: _t("Required"),
            hide: _t("Hide"),
        };
        this.state = proxy({
            modelSearch: "",
            fieldSearch: "",
            models: [],
            selectedModel: null,
            fields: [],
            fieldPerms: {},
            showConfiguredOnly: false,
            loadingModels: false,
            loadingFields: false,
            saving: false,
        });

        onWillStart(async () => {
            await this.loadModels();
        });

        onWillUpdateProps(async (next) => {
            if (next.authorityId !== this.props.authorityId) {
                this.state.selectedModel = null;
                this.state.fields = [];
                this.state.fieldPerms = {};
                await this.loadModels(next);
            }
        });
    }

    get configuredLabel() {
        return _t("%(count)s field(s) configured", { count: this.configuredCount });
    }

    async loadModels(props = this.props) {
        this.state.loadingModels = true;
        try {
            this.state.models = await this.orm.call(
                "openerphk.authority",
                "get_models_for_field_permission",
                [],
                { search: this.state.modelSearch }
            );
            if (
                this.state.selectedModel &&
                !this.state.models.some((m) => m.model === this.state.selectedModel)
            ) {
                this.state.selectedModel = null;
                this.state.fields = [];
                this.state.fieldPerms = {};
            }
            if (!this.state.selectedModel && this.state.models.length) {
                await this.selectModel(this.state.models[0].model, props);
            }
        } finally {
            this.state.loadingModels = false;
        }
    }

    async onModelSearchInput(ev) {
        this.state.modelSearch = ev.target.value;
    }

    async onModelSearchKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            await this.loadModels();
        }
    }

    onFieldSearchInput(ev) {
        this.state.fieldSearch = ev.target.value;
    }

    async selectModel(modelName, props = this.props) {
        this.state.selectedModel = modelName;
        this.state.fieldSearch = "";
        this.state.loadingFields = true;
        try {
            const [fields, auth] = await Promise.all([
                this.orm.call(
                    "openerphk.authority",
                    "get_fields_for_field_permission",
                    [props.authorityId, modelName]
                ),
                this.orm.call(
                    "openerphk.authority",
                    "get_model_field_authority",
                    [props.authorityId, modelName]
                ),
            ]);
            this.state.fields = fields || [];
            const next = {};
            for (const [name, value] of Object.entries(auth?.field_perms || {})) {
                const cfg = normalizeLoadedCfg(value);
                if (cfg) {
                    next[name] = cfg;
                }
            }
            this.state.fieldPerms = next;
        } finally {
            this.state.loadingFields = false;
        }
    }

    get filteredFields() {
        let rows = this.state.fields;
        if (this.state.showConfiguredOnly) {
            rows = rows.filter((f) => this.isEnabled(f.name));
        }
        const q = (this.state.fieldSearch || "").trim().toLowerCase();
        if (!q) {
            return rows;
        }
        return rows.filter((f) => {
            const hay = `${f.string || ""} ${f.name || ""} ${f.type || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }

    toggleShowConfiguredOnly() {
        this.state.showConfiguredOnly = !this.state.showConfiguredOnly;
        if (this.state.showConfiguredOnly) {
            this.state.fieldSearch = "";
        }
    }

    get configuredCount() {
        return Object.keys(this.state.fieldPerms).length;
    }

    getFieldCfg(name) {
        return this.state.fieldPerms[name] || null;
    }

    isEnabled(name) {
        return Boolean(this.state.fieldPerms[name]?.enabled);
    }

    isFlag(name, flag) {
        return Boolean(this.state.fieldPerms[name]?.[flag]);
    }

    async persistPerms() {
        if (!this.state.selectedModel || this.props.readonly) {
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call(
                "openerphk.authority",
                "update_model_field_authority",
                [this.props.authorityId, this.state.selectedModel, { ...this.state.fieldPerms }]
            );
        } finally {
            this.state.saving = false;
        }
    }

    async onToggleEnabled(name, ev) {
        if (this.props.readonly || this.state.saving) {
            return;
        }
        if (ev.target.checked) {
            this.state.fieldPerms[name] = emptyFieldCfg();
        } else {
            delete this.state.fieldPerms[name];
        }
        await this.persistPerms();
    }

    async onToggleFlag(name, flag, ev) {
        if (this.props.readonly || this.state.saving || !this.isEnabled(name)) {
            return;
        }
        const cfg = { ...this.state.fieldPerms[name] };
        const checked = ev.target.checked;
        if (flag === "hide" && checked) {
            cfg.hide = true;
            cfg.required = false;
        } else if (flag === "required" && checked) {
            cfg.required = true;
            cfg.hide = false;
        } else {
            cfg[flag] = checked;
        }
        this.state.fieldPerms[name] = cfg;
        await this.persistPerms();
    }

    async applyBulk(action) {
        if (this.props.readonly || !this.state.selectedModel) {
            return;
        }
        const next = { ...this.state.fieldPerms };
        for (const f of this.filteredFields) {
            if (action === "clear") {
                delete next[f.name];
                continue;
            }
            if (action === "enable") {
                if (!next[f.name]) {
                    next[f.name] = emptyFieldCfg();
                }
                continue;
            }
            if (!next[f.name]) {
                next[f.name] = emptyFieldCfg();
            }
            const cfg = { ...next[f.name], enabled: true };
            if (action === "edit") {
                cfg.edit = true;
            } else if (action === "required") {
                cfg.required = true;
                cfg.hide = false;
            } else if (action === "hide") {
                cfg.hide = true;
                cfg.required = false;
            }
            next[f.name] = cfg;
        }
        this.state.fieldPerms = next;
        await this.persistPerms();
        const msgByAction = {
            enable: _t("Enabled fields in the current list."),
            edit: _t("Set Edit on the current list."),
            required: _t("Set Required on the current list."),
            hide: _t("Set Hide on the current list."),
            clear: _t("Cleared current list (unconfigured fields keep native permissions)."),
        };
        this.notification.add(msgByAction[action] || msgByAction.clear, { type: "success" });
    }

    modelItemClass(modelName) {
        const base = "o_openerphk_field_model_item px-2 py-1 rounded";
        return this.state.selectedModel === modelName
            ? `${base} o_openerphk_field_model_item_active`
            : base;
    }
}
