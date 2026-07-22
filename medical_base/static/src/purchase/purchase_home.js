/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class PurchaseHome extends Component {
    static template = "medical_base.PurchaseHome";
    static props = { "*": true };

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
                "purchase.order",
                "get_medical_purchase_dashboard",
                []
            );
        } catch (error) {
            this.notification.add("Could not load the Purchase dashboard.", { type: "danger" });
            throw error;
        } finally {
            this.state.loading = false;
        }
    }

    formatMoney(value, currency = this.state.data.currency) {
        const amount = new Intl.NumberFormat(undefined, {
            minimumFractionDigits: currency.decimal_places,
            maximumFractionDigits: currency.decimal_places,
        }).format(value || 0);
        return currency.position === "before"
            ? `${currency.symbol} ${amount}`
            : `${amount} ${currency.symbol}`;
    }

    formatOrderMoney(order) {
        return this.formatMoney(order.amount, {
            symbol: order.currency_symbol,
            position: order.currency_position,
            decimal_places: order.currency_decimal_places,
        });
    }

    formatDate(value) {
        if (!value) {
            return "—";
        }
        return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(
            new Date(`${value.replace(" ", "T")}Z`)
        );
    }

    orderQueue(name, domain) {
        return {
            name,
            res_model: "purchase.order",
            domain: [["company_id", "=", this.state.data.company_id], ...domain],
        };
    }

    openQueue(queue) {
        const data = this.state.data;
        const queues = {
            rfqs_to_send: this.orderQueue("RFQs to Send", [["state", "=", "draft"]]),
            rfqs_awaiting_reply: this.orderQueue("RFQs Awaiting Vendor Reply", [["state", "=", "sent"]]),
            late_receipts: {
                name: "Late Receipts",
                res_model: "stock.picking",
                domain: [["company_id", "=", data.company_id], ["picking_type_code", "=", "incoming"], ["purchase_id", "!=", false], ["state", "not in", ["done", "cancel"]], ["scheduled_date", "<", data.server_now]],
            },
            orders_to_bill: this.orderQueue("Purchase Orders to Bill", [["state", "in", ["purchase", "done"]], ["invoice_status", "=", "to invoice"]]),
            vendors: { name: "Vendors", res_model: "res.partner", domain: [["supplier_rank", ">", 0], ["active", "=", true], ["company_id", "in", [false, data.company_id]]] },
            rfqs_this_month: this.orderQueue("RFQs This Month", [["state", "in", ["draft", "sent"]], ["date_order", ">=", data.month_start]]),
            purchase_orders_this_month: this.orderQueue("Purchase Orders This Month", [["state", "in", ["purchase", "done"]], ["date_approve", ">=", data.month_start]]),
            products_purchased: { name: "Purchased Products", res_model: "product.product", domain: [["id", "in", data.queue_ids.purchased_products]] },
            pending_receipts: {
                name: "Pending Receipts",
                res_model: "stock.picking",
                domain: [["company_id", "=", data.company_id], ["picking_type_code", "=", "incoming"], ["purchase_id", "!=", false], ["state", "not in", ["done", "cancel"]]],
            },
            draft_orders: this.orderQueue("Draft RFQs", [["state", "=", "draft"]]),
            sent_orders: this.orderQueue("Sent RFQs", [["state", "=", "sent"]]),
            confirmed_orders: this.orderQueue("Confirmed Purchase Orders", [["state", "=", "purchase"]]),
            locked_orders: this.orderQueue("Locked Purchase Orders", [["state", "=", "done"]]),
            cancelled_orders: this.orderQueue("Cancelled Purchase Orders", [["state", "=", "cancel"]]),
            orders_pending_receipt: this.orderQueue("Orders Pending Receipt", [["id", "in", data.queue_ids.pending_receipt_orders]]),
            fully_billed: this.orderQueue("Fully Billed Purchase Orders", [["state", "in", ["purchase", "done"]], ["invoice_status", "=", "invoiced"]]),
            all_orders: this.orderQueue("Requests for Quotation", []),
        };
        const target = queues[queue];
        if (!target) {
            return;
        }
        return this.action.doAction({
            type: "ir.actions.act_window",
            ...target,
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    openOrder(orderId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Purchase Order",
            res_model: "purchase.order",
            res_id: orderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    createRfq() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "New Request for Quotation",
            res_model: "purchase.order",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("medical_purchase_home", PurchaseHome);
