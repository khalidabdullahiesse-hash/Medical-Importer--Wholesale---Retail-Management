from odoo import api, fields, models


class SaleOrderDashboard(models.Model):
    _inherit = "sale.order"

    @api.model
    def get_medical_sales_dashboard(self):
        """Return current-company operational and commercial Sales KPIs."""
        company = self.env.company
        today = fields.Date.context_today(self)
        month_start = fields.Datetime.to_datetime(today.replace(day=1))

        orders = self.sudo().with_company(company)
        partners = self.env["res.partner"].sudo().with_company(company)
        approvals = self.env["medical.sale.approval"].sudo().with_company(company)
        returns = self.env["medical.sale.return"].sudo().with_company(company)
        pickings = self.env["stock.picking"].sudo().with_company(company)
        moves = self.env["account.move"].sudo().with_company(company)
        move_lines = self.env["account.move.line"].sudo().with_company(company)

        company_domain = [("company_id", "=", company.id)]
        customer_company_domain = [
            "|",
            ("company_id", "=", False),
            ("company_id", "=", company.id),
        ]
        customer_domain = [("customer_rank", ">", 0)] + customer_company_domain
        pending_customer_domain = [
            ("commercial_status", "=", "pending")
        ] + customer_company_domain
        open_order_domain = company_domain + [("state", "in", ("draft", "sent"))]
        confirmed_domain = company_domain + [
            ("state", "in", ("sale", "done")),
            ("date_order", ">=", month_start),
        ]

        month_orders = orders.search(confirmed_domain)
        month_sales = sum(month_orders.mapped("amount_total"))
        month_untaxed = sum(month_orders.mapped("amount_untaxed"))
        month_profit = sum(month_orders.mapped("gross_profit"))
        average_margin = month_untaxed and month_profit / month_untaxed * 100.0 or 0.0

        receivable_domain = company_domain + [
            ("account_id.account_type", "=", "asset_receivable"),
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
            ("amount_residual", "!=", 0),
        ]
        receivable_lines = move_lines.search(receivable_domain)
        open_receivable = sum(receivable_lines.mapped("amount_residual"))
        overdue_receivable = sum(
            receivable_lines.filtered(
                lambda line: line.date_maturity and line.date_maturity < today
            ).mapped("amount_residual")
        )

        uninvoiced_orders = orders.search(
            company_domain + [("state", "in", ("sale", "done"))]
        )
        uninvoiced_amount = sum(
            max(order.amount_total - order.amount_invoiced, 0.0)
            for order in uninvoiced_orders
        )

        recent_orders = orders.search(
            company_domain + [("state", "!=", "cancel")],
            order="date_order desc, id desc",
            limit=8,
        )
        state_labels = dict(self._fields["state"].selection)
        approval_labels = dict(self._fields["commercial_approval_state"].selection)

        return {
            "company_name": company.display_name,
            "currency_id": company.currency_id.id,
            "month_label": month_start.strftime("%B %Y"),
            "month_start": fields.Datetime.to_string(month_start),
            "attention": {
                "pending_customers": partners.search_count(
                    pending_customer_domain
                ),
                "pending_approvals": approvals.search_count(
                    company_domain + [("state", "=", "pending")]
                ),
                "controlled_orders": orders.search_count(
                    open_order_domain + [("commercial_approval_required", "=", True)]
                ),
                "short_expiry_orders": orders.search_count(
                    open_order_domain + [("short_expiry_approval_required", "=", True)]
                ),
            },
            "commercial": {
                "month_sales": month_sales,
                "month_profit": month_profit,
                "average_margin": average_margin,
                "month_orders": len(month_orders),
                "quotation_count": orders.search_count(open_order_domain),
                "quotation_value": sum(orders.search(open_order_domain).mapped("amount_total")),
                "active_customers": partners.search_count(
                    customer_domain + [("commercial_status", "=", "active")]
                ),
            },
            "credit": {
                "open_receivable": open_receivable,
                "overdue_receivable": overdue_receivable,
                "uninvoiced_orders": uninvoiced_amount,
                "draft_invoices": moves.search_count(
                    company_domain
                    + [("move_type", "=", "out_invoice"), ("state", "=", "draft")]
                ),
            },
            "operations": {
                "ready_deliveries": pickings.search_count(
                    company_domain
                    + [("picking_type_code", "=", "outgoing"), ("state", "=", "assigned")]
                ),
                "waiting_deliveries": pickings.search_count(
                    company_domain
                    + [
                        ("picking_type_code", "=", "outgoing"),
                        ("state", "in", ("waiting", "confirmed")),
                    ]
                ),
                "pending_returns": returns.search_count(
                    company_domain + [("state", "in", ("draft", "pending", "approved"))]
                ),
                "quarantine_returns": returns.search_count(
                    company_domain + [("state", "=", "received")]
                ),
            },
            "recent_orders": [
                {
                    "id": order.id,
                    "name": order.name,
                    "customer": order.partner_id.display_name,
                    "date": fields.Datetime.to_string(order.date_order),
                    "amount": order.amount_total,
                    "margin": order.margin_percentage,
                    "state": state_labels.get(order.state, order.state),
                    "approval": approval_labels.get(
                        order.commercial_approval_state,
                        order.commercial_approval_state,
                    ),
                    "approval_key": order.commercial_approval_state,
                }
                for order in recent_orders
            ],
        }
