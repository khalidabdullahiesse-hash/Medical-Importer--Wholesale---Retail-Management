/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const OPERATIONS_MENU_XMLID = "medical_base.menu_medical_operations_root";

const MENU_ICONS = {
    "medical_import_management.menu_new_medical_import_record": "fa-plus",
    "medical_import_management.menu_medical_import_records": "fa-file-text-o",
    "medical_base.menu_medical_import_shipments": "fa-ship",
    "medical_base.menu_medical_compliance_documents": "fa-certificate",
    "medical_base.menu_medical_temperature_logs": "fa-thermometer-half",
    "medical_base.menu_medical_recalls": "fa-exclamation-triangle",
};

export class MedicalOperationsHome extends Component {
    static template = "medical_base.MedicalOperationsHome";
    static props = { "*": true };

    setup() {
        this.menuService = useService("menu");
    }

    get sections() {
        const app = this.menuService.getApps().find(
            (menu) => menu.xmlid === OPERATIONS_MENU_XMLID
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

registry.category("actions").add("medical_operations_home", MedicalOperationsHome);
