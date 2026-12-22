/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";

const loadMenusUrl = `/web/webclient/load_menus`;
const menuServiceRegistry = registry.category("services");

function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
}

function deepDeleteSubChildren(menusData, delete_ids) {
    for (let i = 0; i < delete_ids.length; i++) {
        if (!menusData[delete_ids[i]]) {
            continue;
        }
        if (menusData[delete_ids[i]].children.length == 0) {
            delete menusData[delete_ids[i]];
        } else {
            deepDeleteSubChildren(menusData, menusData[delete_ids[i]].children);
            delete menusData[delete_ids[i]];
        }
    }
}

function isSubArray(arr1, arr2) {
    if (arr2.length == 0) {
        return false;
    }
    return arr2.every((item) => arr1.includes(item));
}

function cleanRootChildren(menusData, delete_ids) {
    Object.keys(menusData).forEach((key) => {
        if (
            isSubArray(delete_ids, menusData[key].children) &&
            menusData["root"].children.includes(menusData[key].id)
        ) {
            delete menusData[key];
        }
    });
}

function cleanChildrenNum(menusData, delete_ids) {
    let res = [];
    let rm = [];
    Object.keys(menusData).forEach((key) => {
        if (isSubArray(delete_ids, menusData[key].children)) {
            res.push(menusData[key].id);
            rm.push(menusData[key].id);
            delete menusData[key];
        } else {
            menusData[key].children = menusData[key].children.filter(
                (item) => !delete_ids.includes(item)
            );
        }
    });
    if (res.length > 0) {
        return rm.concat(cleanChildrenNum(menusData, res));
    }
    return rm;
}

function getArrIntersection(arr1, arr2) {
    let arr3 = [];
    let hashmap = {};

    arr1.forEach(function (element) {
        hashmap[element] = 1;
    });

    arr2.forEach(function (element) {
        if (hashmap[element] === 1) {
            arr3.push(element);
            hashmap[element]++;
        }
    });
    return arr3;
}

function applyAuthorityFilter(menusData, force_menu) {
    const useNative = Boolean(force_menu && force_menu.use_native);
    if (useNative) {
        force_menu = { root: [], hide: [], app: [] };
    }
    let root_list = force_menu["root"] || [];
    let hide_list = force_menu["hide"] || [];
    if (root_list.length > 0) {
        let _menusData = deepClone(menusData);
        menusData["root"].children = getArrIntersection(
            menusData["root"].children,
            root_list
        );
        let temp = [];
        for (let i = 0; i < _menusData["root"].children.length; i++) {
            if (root_list.indexOf(_menusData["root"].children[i]) == -1) {
                temp.push(_menusData["root"].children[i]);
            }
        }
        deepDeleteSubChildren(menusData, temp);
    }
    if (hide_list.length > 0) {
        cleanRootChildren(menusData, hide_list);
        deepDeleteSubChildren(menusData, hide_list);
        cleanChildrenNum(menusData, hide_list);
    }
    if (
        !useNative &&
        user.userId != 2 &&
        root_list.length == 0 &&
        hide_list.length == 0
    ) {
        // 当用户不为admin 且没有配置任何权限时，不给此用户查看正常菜单功能
        menusData = { root: menusData["root"] };
        menusData["root"]["xmlid"] =
            "maidoo_access_control.openerphk_authority_menu_null_data";
        menusData["root"]["children"] = [];
    }
    return menusData;
}

export const menuService = {
    dependencies: ["action"],
    async start(env) {
        let currentAppId;
        let menusData;

        const fetchMenus = async (reload) => {
            if (!reload && odoo.loadMenusPromise) {
                return odoo.loadMenusPromise;
            }
            const res = await browser.fetch(loadMenusUrl, { cache: "no-store" });
            if (!res.ok) {
                throw new Error("Error while fetching menus");
            }
            return res.json();
        };

        const force_menu = await rpc(
            "/web/dataset/call_kw/openerphk.authority/get_users_menu",
            {
                model: "openerphk.authority",
                method: "get_users_menu",
                args: [],
                kwargs: {},
            }
        );

        menusData = applyAuthorityFilter(deepClone(await fetchMenus()), force_menu);

        function findFirstActionableMenu(menu) {
            if (!menu) {
                return null;
            }
            for (const childId of menu.children || []) {
                const child = menusData[childId];
                if (!child) {
                    continue;
                }
                if (child.actionID) {
                    return child;
                }
                const deep = findFirstActionableMenu(child);
                if (deep) {
                    return deep;
                }
            }
            return null;
        }

        function _getMenu(menuId) {
            return menusData[menuId];
        }

        function setCurrentMenu(menu) {
            menu = typeof menu === "number" ? _getMenu(menu) : menu;
            if (menu && menu.appID !== currentAppId) {
                currentAppId = menu.appID;
                browser.sessionStorage.setItem("menu_id", currentAppId);
                env.bus.trigger("MENUS:APP-CHANGED");
            }
        }

        return {
            getAll() {
                return Object.values(menusData);
            },
            getApps() {
                return this.getMenu("root").children.map((mid) => this.getMenu(mid));
            },
            getMenu: _getMenu,
            getCurrentApp() {
                if (!currentAppId) {
                    return;
                }
                return this.getMenu(currentAppId);
            },
            getMenuAsTree(menuID) {
                const menu = this.getMenu(menuID);
                if (!menu.childrenTree) {
                    menu.childrenTree = menu.children.map((mid) =>
                        this.getMenuAsTree(mid)
                    );
                }
                return menu;
            },
            async selectMenu(menu) {
                menu = typeof menu === "number" ? this.getMenu(menu) : menu;
                if (!menu) {
                    return;
                }
                // 若当前菜单(常见于一级应用菜单)绑定的 action 已不再可见，
                // 则优先跳到本菜单下第一个仍可访问的子菜单 action。
                let target = menu;
                const firstChildActionMenu = findFirstActionableMenu(menu);
                if (firstChildActionMenu) {
                    target = firstChildActionMenu;
                }
                if (!target.actionID) {
                    return;
                }
                await env.services.action.doAction(target.actionID, {
                    clearBreadcrumbs: true,
                    onActionReady: () => {
                        setCurrentMenu(target);
                    },
                });
            },
            setCurrentMenu,
            async reload() {
                const raw = await fetchMenus(true);
                menusData = applyAuthorityFilter(deepClone(raw), force_menu);
                env.bus.trigger("MENUS:APP-CHANGED");
            },
        };
    },
};

menuServiceRegistry.remove("menu");
menuServiceRegistry.add("menu", menuService);
