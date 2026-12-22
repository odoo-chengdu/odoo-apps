/** @odoo-module **/

import { Domain } from "@web/core/domain";
import { DomainSelector } from "@web/core/domain_selector/domain_selector";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

import { Component, proxy, t, useProps, onWillStart, onWillUpdateProps } from "@odoo/owl";  // Odoo 20 / Owl 3

export class AuthorityRecordPermissionPanel extends Component {
    static template = "maidoo_access_control.AuthorityRecordPermissionPanel";
    static components = { DomainSelector };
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
            recordHint: _t(
                "Enable to apply the domain; when disabled, native Odoo record rules apply (domain is kept). Multiple roles are combined with OR."
            ),
            loadingModels: _t("Loading models…"),
            noMatchingModels: _t("No matching models"),
            selectModel: _t("Select a model on the left"),
            loadingDomain: _t("Loading domain…"),
            enabled: _t("Enabled"),
            saveDomain: _t("Save Domain"),
            clearNative: _t("Clear (Native)"),
            insertUid: _t("Current user (uid)"),
            insertMyData: _t("My data (create_uid)"),
        };
        this.state = proxy({
            modelSearch: "",
            models: [],
            selectedModel: null,
            enabled: false,
            hasRecord: false,
            domain: "[]",
            loadingModels: false,
            loadingDomain: false,
            saving: false,
        });

        onWillStart(async () => {
            await this.loadModels();
        });

        onWillUpdateProps(async (next) => {
            if (next.authorityId !== this.props.authorityId) {
                this.state.selectedModel = null;
                this.state.enabled = false;
                this.state.hasRecord = false;
                this.state.domain = "[]";
                await this.loadModels(next);
            }
        });
    }

    get domainSelectorReadonly() {
        // 未启用或只读时不可改域名；DomainSelector 默认 readonly=true
        return Boolean(this.props.readonly) || !this.state.enabled;
    }

    get statusLabel() {
        if (!this.state.selectedModel) {
            return "";
        }
        if (this.state.enabled) {
            return _t("Enabled");
        }
        if (this.state.hasRecord) {
            return _t("Disabled (native)");
        }
        return _t("Native");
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
                this.state.enabled = false;
                this.state.hasRecord = false;
                this.state.domain = "[]";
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

    async selectModel(modelName, props = this.props) {
        this.state.selectedModel = modelName;
        this.state.loadingDomain = true;
        try {
            const auth = await this.orm.call(
                "openerphk.authority",
                "get_model_record_authority",
                [props.authorityId, modelName]
            );
            this.state.enabled = Boolean(auth?.enabled);
            this.state.hasRecord = Boolean(auth?.configured);
            this.state.domain = auth?.domain || "[]";
        } finally {
            this.state.loadingDomain = false;
        }
    }

    onDomainUpdate(domain) {
        this.state.domain = domain;
    }

    /** AND [("user_id", "=", uid)] — left field can be changed in the visual editor. */
    insertCurrentUser() {
        if (this.domainSelectorReadonly) {
            return;
        }
        try {
            const next = Domain.and([
                new Domain(`[("user_id", "=", uid)]`),
                new Domain(this.state.domain || "[]"),
            ]);
            this.state.domain = next.toString();
        } catch (error) {
            this.notification.add(error.message || _t("Invalid domain."), { type: "danger" });
        }
    }

    /** AND [("create_uid", "=", uid)] — left field can be changed in the visual editor. */
    insertMyData() {
        if (this.domainSelectorReadonly) {
            return;
        }
        try {
            const next = Domain.and([
                new Domain(`[("create_uid", "=", uid)]`),
                new Domain(this.state.domain || "[]"),
            ]);
            this.state.domain = next.toString();
        } catch (error) {
            this.notification.add(error.message || _t("Invalid domain."), { type: "danger" });
        }
    }

    async persist(enabled = this.state.enabled) {
        if (this.props.readonly || !this.state.selectedModel) {
            return;
        }
        this.state.saving = true;
        try {
            const res = await this.orm.call(
                "openerphk.authority",
                "update_model_record_authority",
                [this.props.authorityId, this.state.selectedModel],
                {
                    domain: this.state.domain || "[]",
                    enabled: Boolean(enabled),
                }
            );
            this.state.enabled = Boolean(res.enabled);
            this.state.hasRecord = Boolean(res.configured);
            this.state.domain = res.domain || "[]";
            return res;
        } catch (e) {
            this.notification.add(e?.data?.message || e.message || _t("Save failed."), {
                type: "danger",
            });
            throw e;
        } finally {
            this.state.saving = false;
        }
    }

    async onToggleEnabled(ev) {
        const enabled = ev.target.checked;
        this.state.enabled = enabled;
        try {
            await this.persist(enabled);
            this.notification.add(
                enabled
                    ? _t("Record permission enabled.")
                    : _t("Record permission disabled; native rules apply."),
                { type: "success" }
            );
        } catch {
            this.state.enabled = !enabled;
        }
    }

    async enableAndSave() {
        this.state.enabled = true;
        try {
            await this.persist(true);
            this.notification.add(_t("Record domain saved."), { type: "success" });
        } catch {
            // notification already shown
        }
    }

    async clearToNative() {
        if (this.props.readonly || !this.state.selectedModel) {
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call(
                "openerphk.authority",
                "update_model_record_authority",
                [this.props.authorityId, this.state.selectedModel],
                { configured: false }
            );
            this.state.enabled = false;
            this.state.hasRecord = false;
            this.state.domain = "[]";
            this.notification.add(_t("Cleared; native record permissions restored."), {
                type: "success",
            });
        } finally {
            this.state.saving = false;
        }
    }

    modelItemClass(modelName) {
        const base = "o_openerphk_field_model_item px-2 py-1 rounded";
        return this.state.selectedModel === modelName
            ? `${base} o_openerphk_field_model_item_active`
            : base;
    }
}
