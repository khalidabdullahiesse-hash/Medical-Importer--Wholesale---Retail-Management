import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class MedicalInventoryDashboard extends Component {
    static template = "medical_expiry_management.MedicalInventoryDashboard";
    static props = ["*"];

    setup() {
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
                "stock.picking",
                "get_medical_inventory_dashboard",
                []
            );
        } catch (error) {
            this.notification.add("Could not load the Inventory dashboard.", {
                type: "danger",
            });
            throw error;
        } finally {
            this.state.loading = false;
        }
    }

    formatQuantity(value) {
        return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value || 0);
    }

    openQueue(queue) {
        const data = this.state.data;
        const queues = {
            expired_lots: {
                name: "Expired Lots in Stock",
                res_model: "stock.lot",
                domain: [["id", "in", data.queue_ids.expired_lots]],
            },
            expiring_lots: {
                name: "Lots Expiring Within 30 Days",
                res_model: "stock.lot",
                domain: [["id", "in", data.queue_ids.expiring_lots]],
            },
            quarantine_lots: {
                name: "Lots Awaiting Quality Release",
                res_model: "stock.lot",
                domain: [["id", "in", data.queue_ids.quarantine_lots]],
            },
            late_transfers: {
                name: "Late Transfers",
                res_model: "stock.picking",
                domain: [["state", "not in", ["done", "cancel"]], ["scheduled_date", "<", data.server_now]],
            },
            stocked_products: {
                name: "Stock on Hand",
                res_model: "stock.quant",
                domain: [["location_id.usage", "=", "internal"], ["quantity", ">", 0]],
            },
            receipts_waiting: this.pickingQueue("Waiting Receipts", "incoming", ["draft", "waiting", "confirmed"]),
            receipts_ready: this.pickingQueue("Ready Receipts", "incoming", ["assigned"]),
            deliveries_waiting: this.pickingQueue("Waiting Deliveries", "outgoing", ["draft", "waiting", "confirmed"]),
            deliveries_ready: this.pickingQueue("Ready Deliveries", "outgoing", ["assigned"]),
            internal_transfers: this.pickingQueue("Internal Transfers", "internal", ["draft", "waiting", "confirmed", "assigned"]),
            late_receipts: this.latePickingQueue("Late Receipts", "incoming"),
            late_deliveries: this.latePickingQueue("Late Deliveries", "outgoing"),
            released_lots: this.lotIdQueue("Released Lots in Stock", data.queue_ids.released_lots),
            rejected_lots: this.lotIdQueue("Rejected Lots in Stock", data.queue_ids.rejected_lots),
            recalled_lots: this.lotIdQueue("Recalled Lots in Stock", data.queue_ids.recalled_lots),
            all_transfers: {
                name: "Transfers",
                res_model: "stock.picking",
                domain: [],
            },
        };
        return this.action.doAction({
            type: "ir.actions.act_window",
            ...queues[queue],
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    pickingQueue(name, code, states) {
        return {
            name,
            res_model: "stock.picking",
            domain: [["picking_type_code", "=", code], ["state", "in", states]],
        };
    }

    latePickingQueue(name, code) {
        return {
            name,
            res_model: "stock.picking",
            domain: [["picking_type_code", "=", code], ["state", "not in", ["done", "cancel"]], ["scheduled_date", "<", this.state.data.server_now]],
        };
    }

    lotIdQueue(name, ids) {
        return {
            name,
            res_model: "stock.lot",
            domain: [["id", "in", ids]],
        };
    }

    openTransfer(transferId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Transfer",
            res_model: "stock.picking",
            res_id: transferId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    createTransfer() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "New Transfer",
            res_model: "stock.picking",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add(
    "medical_expiry_management.inventory_dashboard",
    MedicalInventoryDashboard
);
