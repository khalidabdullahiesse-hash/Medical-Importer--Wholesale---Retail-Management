import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatMonetary } from "@web/views/fields/formatters";

export class GlobalHealFinanceDashboard extends Component {
    static template = "globalheal_finance_control.FinanceDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            data: {},
            options: {
                period: "month",
                date_from: "",
                date_to: "",
                warehouse_id: "",
                currency_id: "",
            },
        });
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call(
                "account.move",
                "get_globalheal_finance_dashboard",
                [this.state.options]
            );
            if (!this.state.options.currency_id) {
                this.state.options.currency_id = this.state.data.currency_id;
            }
        } catch (error) {
            this.notification.add("Could not load the Finance dashboard.", {
                type: "danger",
            });
            throw error;
        } finally {
            this.state.loading = false;
        }
    }

    async onFilterChange(key, event) {
        this.state.options[key] = ["warehouse_id", "currency_id"].includes(key)
            ? Number(event.target.value) || ""
            : event.target.value;
        if (key !== "period" || event.target.value !== "custom") {
            await this.loadData();
        }
    }

    formatMoney(value) {
        return formatMonetary(value || 0, {
            currencyId: this.state.data.currency_id,
        });
    }

    formatPercent(value) {
        return `${Number(value || 0).toFixed(1)}%`;
    }

    barWidth(value, items, key = "amount") {
        const maximum = Math.max(...(items || []).map((item) => Math.abs(item[key] || 0)), 1);
        return `width: ${Math.max(2, Math.abs(value || 0) / maximum * 100)}%`;
    }

    alertClass(severity) {
        return `o_finance_alert o_${severity || "info"}`;
    }

    openAlert(alert) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: alert.label,
            res_model: alert.model,
            domain: alert.domain,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    openQueue(queue) {
        const today = new Date().toISOString().slice(0, 10);
        const queues = {
            open_receivables: {
                name: "Open Receivables",
                res_model: "account.move.line",
                domain: [
                    ["account_id.account_type", "=", "asset_receivable"],
                    ["parent_state", "=", "posted"],
                    ["reconciled", "=", false],
                ],
            },
            overdue_receivables: {
                name: "Overdue Receivables",
                res_model: "account.move.line",
                domain: [
                    ["account_id.account_type", "=", "asset_receivable"],
                    ["parent_state", "=", "posted"],
                    ["reconciled", "=", false],
                    ["date_maturity", "<", today],
                ],
            },
            open_payables: {
                name: "Open Payables",
                res_model: "account.move.line",
                domain: [
                    ["account_id.account_type", "=", "liability_payable"],
                    ["parent_state", "=", "posted"],
                    ["reconciled", "=", false],
                ],
            },
            inventory: {
                name: "Current Inventory Valuation",
                res_model: "stock.move",
                domain: [["remaining_qty", "=", true]],
            },
            landed_costs: {
                name: "Import Landed Costs",
                res_model: "stock.landed.cost",
                domain: [],
            },
        };
        const queueAction = queues[queue];
        if (!queueAction) {
            return;
        }
        return this.action.doAction({
            type: "ir.actions.act_window",
            ...queueAction,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    openPartner(partnerId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Customer",
            res_model: "res.partner",
            res_id: partnerId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add(
    "globalheal_finance_control.dashboard",
    GlobalHealFinanceDashboard
);
