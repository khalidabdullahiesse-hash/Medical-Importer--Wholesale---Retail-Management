/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const PURCHASE_MENU_XMLID = "purchase.menu_purchase_root";

const MENU_ICONS = {
    "purchase.menu_purchase_rfq": "fa-file-text-o",
    "purchase.menu_purchase_form_action": "fa-shopping-cart",
    "purchase.menu_procurement_management_supplier_name": "fa-truck",
    "purchase.menu_procurement_partner_contact_form": "fa-cube",
    "purchase.product_product_menu": "fa-cubes",
    "purchase.purchase_report": "fa-line-chart",
    "purchase.menu_purchase_general_settings": "fa-cog",
    "purchase.menu_product_pricelist_action2_purchase": "fa-tags",
    "purchase.menu_product_attribute_action": "fa-list-alt",
    "purchase.menu_product_category_config_purchase": "fa-sitemap",
    "purchase.menu_purchase_uom_form_action": "fa-balance-scale",
};

export class PurchaseHome extends Component {
    static template = "medical_base.PurchaseHome";
    static props = { "*": true };

    setup() {
        this.menuService = useService("menu");
    }

    get sections() {
        const app = this.menuService.getApps().find(
            (menu) => menu.xmlid === PURCHASE_MENU_XMLID
        );
        if (!app) {
            return [];
        }
        return this.menuService
            .getMenuAsTree(app.id)
            .childrenTree.map((section) => ({
                ...section,
                items: this.getActionMenus(section),
            }))
            .filter((section) => section.items.length);
    }

    getActionMenus(menu) {
        const children = menu.childrenTree || [];
        return [
            ...(menu.actionID ? [menu] : []),
            ...children.flatMap((child) => this.getActionMenus(child)),
        ];
    }

    getMenuIcon(menu) {
        return MENU_ICONS[menu.xmlid] || "fa-folder-open-o";
    }

    getMenuHref(menu) {
        return `/odoo/${menu.actionPath || `action-${menu.actionID}`}`;
    }

    openMenu(menu) {
        return this.menuService.selectMenu(menu);
    }
}

registry.category("actions").add("medical_purchase_home", PurchaseHome);
