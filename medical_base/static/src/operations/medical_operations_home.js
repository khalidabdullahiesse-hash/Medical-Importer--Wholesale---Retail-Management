/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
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
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({ loading: true, data: {} });
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call(
                "medical.import.shipment",
                "get_medical_operations_dashboard",
                []
            );
        } catch (error) {
            this.notification.add("Could not load Medical Operations data.", {
                type: "danger",
            });
        } finally {
            this.state.loading = false;
        }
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

    createShipment() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "New Import Shipment",
            res_model: "medical.import.shipment",
            views: [[false, "form"]],
            target: "current",
        });
    }

    openShipment(shipmentId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Import Shipment",
            res_model: "medical.import.shipment",
            res_id: shipmentId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openQueue(queue) {
        const today = this.state.data.server_today;
        const deadline = this.state.data.document_deadline;
        const queues = {
            active_shipments: this.shipmentQueue("Active Import Shipments", [
                ["state", "in", ["draft", "in_transit", "customs", "quarantine", "released"]],
            ]),
            in_transit: this.shipmentQueue("Shipments In Transit", [["state", "=", "in_transit"]]),
            draft: this.shipmentQueue("Draft Shipments", [["state", "=", "draft"]]),
            customs: this.shipmentQueue("Customs Clearance", [["state", "=", "customs"]]),
            quarantine: this.shipmentQueue("Quality Quarantine", [["state", "=", "quarantine"]]),
            released: this.shipmentQueue("Released Shipments", [["state", "=", "released"]]),
            closed: this.shipmentQueue("Closed Shipments", [["state", "=", "closed"]]),
            overdue_arrivals: this.shipmentQueue("Overdue Arrivals", [
                ["state", "in", ["draft", "in_transit", "customs"]],
                ["expected_arrival_date", "<", today],
            ]),
            documents_expiring: {
                name: "Documents Expiring Within 30 Days",
                res_model: "medical.compliance.document",
                domain: [["active", "=", true], ["expiry_date", ">=", today], ["expiry_date", "<=", deadline]],
            },
            temperature_excursions: {
                name: "Temperature Excursions",
                res_model: "medical.temperature.log",
                domain: [["excursion", "=", true]],
            },
            open_recalls: {
                name: "Open Product Recalls",
                res_model: "medical.recall",
                domain: [["state", "in", ["draft", "notified", "recovering"]]],
            },
            all_shipments: this.shipmentQueue("Import Shipments", []),
        };
        return this.action.doAction({
            type: "ir.actions.act_window",
            ...queues[queue],
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    shipmentQueue(name, domain) {
        return { name, res_model: "medical.import.shipment", domain };
    }
}

registry.category("actions").add("medical_operations_home", MedicalOperationsHome);
