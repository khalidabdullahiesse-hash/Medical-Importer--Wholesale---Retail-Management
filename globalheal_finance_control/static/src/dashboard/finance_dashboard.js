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
        this.state = useState({ loading: true, data: {} });
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call(
                "account.move",
                "get_globalheal_finance_dashboard",
                []
            );
        } catch (error) {
            this.notification.add("Could not load the Finance dashboard.", { type: "danger" });
            throw error;
        } finally {
            this.state.loading = false;
        }
    }

    formatMoney(value) {
        return formatMonetary(value || 0, { currencyId: this.state.data.currency_id });
    }

    openQueue(queue) {
        const queues = {
            pending_finance_approvals: {
                name: "Pending Finance Approvals",
                res_model: "globalheal.finance.approval",
                domain: [["state", "=", "pending"], ["is_current", "=", true]],
            },
            draft_vendor_bills: {
                name: "Draft Vendor Bills",
                res_model: "account.move",
                domain: [["move_type", "=", "in_invoice"], ["state", "=", "draft"]],
            },
            draft_credit_notes: {
                name: "Draft Customer Credit Notes",
                res_model: "account.move",
                domain: [["move_type", "=", "out_refund"], ["state", "=", "draft"]],
            },
            draft_landed_costs: {
                name: "Draft Landed Costs",
                res_model: "stock.landed.cost",
                domain: [["state", "=", "draft"]],
            },
            open_receivables: {
                name: "Open Receivables",
                res_model: "account.move.line",
                domain: [["account_id.account_type", "=", "asset_receivable"], ["parent_state", "=", "posted"], ["reconciled", "=", false]],
            },
            open_payables: {
                name: "Open Payables",
                res_model: "account.move.line",
                domain: [["account_id.account_type", "=", "liability_payable"], ["parent_state", "=", "posted"], ["reconciled", "=", false]],
            },
        };
        const queueAction = queues[queue];
        return this.action.doAction({
            type: "ir.actions.act_window",
            ...queueAction,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add(
    "globalheal_finance_control.dashboard",
    GlobalHealFinanceDashboard
);

