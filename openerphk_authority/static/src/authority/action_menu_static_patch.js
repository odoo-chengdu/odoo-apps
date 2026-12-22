/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { ListController } from "@web/views/list/list_controller";
import { FormController } from "@web/views/form/form_controller";

function openerphkWrapStaticItem(self, item, flagOk) {
    if (!item) {
        return item;
    }
    const origAvail = item.isAvailable;
    return {
        ...item,
        isAvailable: () => {
            const base = origAvail === undefined ? true : origAvail.call(self);
            return base && flagOk;
        },
    };
}

function openerphkApplyStaticFlagsToItems(self, items, flags) {
    if (!flags || !flags.apply) {
        return items;
    }
    const out = { ...items };
    if (out.export) {
        out.export = openerphkWrapStaticItem(self, out.export, !!flags.export);
    }
    if (out.duplicate) {
        out.duplicate = openerphkWrapStaticItem(self, out.duplicate, !!flags.duplicate);
    }
    if (out.delete) {
        out.delete = openerphkWrapStaticItem(self, out.delete, !!flags.delete);
    }
    if (out.archive) {
        out.archive = openerphkWrapStaticItem(self, out.archive, !!flags.archive);
    }
    if (out.unarchive) {
        out.unarchive = openerphkWrapStaticItem(self, out.unarchive, !!flags.archive);
    }
    return out;
}

patch(ListController.prototype, {
    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        const flags = this.props.info?.actionMenus?.openerphkStaticMenuFlags;
        return openerphkApplyStaticFlagsToItems(this, items, flags);
    },
});

patch(FormController.prototype, {
    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        const flags = this.props.info?.actionMenus?.openerphkStaticMenuFlags;
        return openerphkApplyStaticFlagsToItems(this, items, flags);
    },
});
