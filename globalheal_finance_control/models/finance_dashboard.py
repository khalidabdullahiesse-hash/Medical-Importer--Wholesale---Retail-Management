from datetime import timedelta

from odoo import api, fields, models


class AccountMoveGlobalHealDashboard(models.Model):
    _inherit = "account.move"

    @api.model
    def get_globalheal_finance_dashboard(self):
        company = self.env.company
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        move_lines = self.env["account.move.line"].sudo().with_company(company)
        moves = self.sudo().with_company(company)
        payments = self.env["account.payment"].sudo().with_company(company)
        approvals = self.env["globalheal.finance.approval"].sudo().with_company(company)
        landed_costs = self.env["stock.landed.cost"].sudo().with_company(company)

        base_line_domain = [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
        ]
        receivables = move_lines.search(
            base_line_domain + [("account_id.account_type", "=", "asset_receivable")]
        )
        payables = move_lines.search(
            base_line_domain + [("account_id.account_type", "=", "liability_payable")]
        )

        def positive_residual(lines):
            return sum(lines.mapped("amount_residual"))

        overdue_receivables = receivables.filtered(
            lambda line: line.date_maturity and line.date_maturity < today
        )
        overdue_payables = payables.filtered(
            lambda line: line.date_maturity and line.date_maturity < today
        )
        due_next_30 = receivables.filtered(
            lambda line: line.date_maturity
            and today <= line.date_maturity <= today + timedelta(days=30)
        )
        company_domain = [("company_id", "=", company.id)]
        month_domain = company_domain + [("date", ">=", month_start)]
        posted_customer_invoices = moves.search(
            month_domain + [("move_type", "=", "out_invoice"), ("state", "=", "posted")]
        )
        posted_payments = payments.search(
            month_domain + [("state", "=", "in_process")]
        )

        return {
            "company_name": company.display_name,
            "currency_id": company.currency_id.id,
            "month_label": month_start.strftime("%B %Y"),
            "attention": {
                "pending_finance_approvals": approvals.search_count(
                    company_domain + [("state", "=", "pending"), ("is_current", "=", True)]
                ),
                "draft_vendor_bills": moves.search_count(
                    company_domain + [("move_type", "=", "in_invoice"), ("state", "=", "draft")]
                ),
                "draft_credit_notes": moves.search_count(
                    company_domain + [("move_type", "=", "out_refund"), ("state", "=", "draft")]
                ),
                "draft_landed_costs": landed_costs.search_count(
                    company_domain + [("state", "=", "draft")]
                ),
            },
            "receivables": {
                "open": positive_residual(receivables),
                "overdue": positive_residual(overdue_receivables),
                "due_next_30": positive_residual(due_next_30),
                "count": len(receivables),
            },
            "payables": {
                "open": -positive_residual(payables),
                "overdue": -positive_residual(overdue_payables),
                "count": len(payables),
            },
            "month": {
                "invoiced_sales": sum(posted_customer_invoices.mapped("amount_total_signed")),
                "customer_receipts": sum(
                    posted_payments.filtered(
                        lambda payment: payment.payment_type == "inbound"
                    ).mapped("amount_company_currency_signed")
                ),
                "supplier_payments": -sum(
                    posted_payments.filtered(
                        lambda payment: payment.payment_type == "outbound"
                    ).mapped("amount_company_currency_signed")
                ),
            },
        }

