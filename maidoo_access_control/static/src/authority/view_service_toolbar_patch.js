/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { viewService } from "@web/views/view_service";

function openerphkAllowBindingActionItem(item, actWindowIds, serverIds) {
    const t = item.type;
    const id = item.id;
    if (t === "ir.actions.act_window") {
        if (actWindowIds == null) {
            return true;
        }
        return actWindowIds.includes(id);
    }
    if (t === "ir.actions.server") {
        if (serverIds == null) {
            return true;
        }
        return serverIds.includes(id);
    }
    // 原生 _get_bindings 的 read 未带 type 时：仅当两类都配置了白名单时用 id 并集判断
    if (t == null && id != null && actWindowIds != null && serverIds != null) {
        return actWindowIds.includes(id) || serverIds.includes(id);
    }
    return true;
}

function openerphkAllowPrintItem(item, reportIds) {
    if (reportIds == null) {
        return true;
    }
    return reportIds.includes(item.id);
}

async function openerphkApplyToolbarMenus(orm, resModel, viewDescriptions) {
    const views = viewDescriptions.views || {};
    const [rule, staticPerm] = await Promise.all([
        orm.call("openerphk.authority", "get_toolbar_binding_filter", [resModel]),
        orm.call("openerphk.authority", "get_action_menu_static_permission", [resModel]),
    ]);
    for (const vt of Object.keys(views)) {
        const am = views[vt].actionMenus;
        if (!am) {
            continue;
        }
        if (staticPerm && staticPerm.apply) {
            am.openerphkStaticMenuFlags = staticPerm;
        }
        if (rule && rule.restricted) {
            const actWindowIds = rule.act_window_ids;
            const serverIds = rule.server_ids;
            const reportIds = rule.report_ids;
            if (Array.isArray(am.action)) {
                am.action = am.action.filter((it) =>
                    openerphkAllowBindingActionItem(it, actWindowIds, serverIds)
                );
            }
            if (Array.isArray(am.print)) {
                am.print = am.print.filter((it) => openerphkAllowPrintItem(it, reportIds));
            }
        }
    }
}

patch(viewService, {
    start(env, services) {
        const api = super.start(...arguments);
        const { loadViews } = api;
        const { orm } = services;
        api.loadViews = async (params, options) => {
            const viewDescriptions = await loadViews(params, options);
            try {
                if (params.resModel) {
                    await openerphkApplyToolbarMenus(orm, params.resModel, viewDescriptions);
                }
            } catch (e) {
                console.error("[maidoo_access_control] toolbar binding filter failed", e);
            }
            return viewDescriptions;
        };
        return api;
    },
});
