import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatMonetary } from "@web/views/fields/formatters";

export class MedicalSalesDashboard extends Component {
    static template = "medical_sales_control.MedicalSalesDashboard";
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
                "sale.order",
                "get_medical_sales_dashboard",
                []
            );
        } catch (error) {
            this.notification.add("Could not load the Sales dashboard.", { type: "danger" });
            throw error;
        } finally {
            this.state.loading = false;
        }
    }

    formatMoney(value) {
        return formatMonetary(value || 0, { currencyId: this.state.data.currency_id });
    }

    formatMargin(value) {
        return `${(value || 0).toFixed(1)}%`;
    }

    openQueue(queue) {
        const queues = {
            pending_customers: {
                name: "Pending Customer Approvals",
                res_model: "res.partner",
                domain: [["customer_rank", ">", 0], ["commercial_status", "=", "pending"]],
            },
            pending_approvals: {
                name: "Pending Order Approvals",
                res_model: "medical.sale.approval",
                domain: [["state", "=", "pending"]],
            },
            controlled_orders: {
                name: "Controlled Orders",
                res_model: "sale.order",
                domain: [["state", "in", ["draft", "sent"]], ["commercial_approval_required", "=", true]],
            },
            short_expiry_orders: {
                name: "Short-expiry Orders",
                res_model: "sale.order",
                domain: [["state", "in", ["draft", "sent"]], ["short_expiry_approval_required", "=", true]],
            },
            quotations: {
                name: "Quotations",
                res_model: "sale.order",
                domain: [["state", "in", ["draft", "sent"]]],
            },
            active_customers: {
                name: "Active Customers",
                res_model: "res.partner",
                domain: [["customer_rank", ">", 0], ["commercial_status", "=", "active"]],
            },
            month_orders: {
                name: "This Month's Sales Orders",
                res_model: "sale.order",
                domain: [["state", "in", ["sale", "done"]], ["date_order", ">=", this.state.data.month_start]],
            },
            ready_deliveries: {
                name: "Ready Deliveries",
                res_model: "stock.picking",
                domain: [["picking_type_code", "=", "outgoing"], ["state", "=", "assigned"]],
            },
            waiting_deliveries: {
                name: "Waiting Deliveries",
                res_model: "stock.picking",
                domain: [["picking_type_code", "=", "outgoing"], ["state", "in", ["waiting", "confirmed"]]],
            },
            pending_returns: {
                name: "Pending Medical Returns",
                res_model: "medical.sale.return",
                domain: [["state", "in", ["draft", "pending", "approved"]]],
            },
            quarantine_returns: {
                name: "Returns in Quarantine",
                res_model: "medical.sale.return",
                domain: [["state", "=", "received"]],
            },
            draft_invoices: {
                name: "Draft Customer Invoices",
                res_model: "account.move",
                domain: [["move_type", "=", "out_invoice"], ["state", "=", "draft"]],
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

    openOrder(orderId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Sales Order",
            res_model: "sale.order",
            res_id: orderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    createQuotation() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "New Quotation",
            res_model: "sale.order",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("medical_sales_control.dashboard", MedicalSalesDashboard);
