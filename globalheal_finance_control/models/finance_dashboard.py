from collections import defaultdict
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class AccountMoveGlobalHealDashboard(models.Model):
    _inherit = "account.move"

    @api.model
    def get_globalheal_finance_dashboard(self, options=None):
        """Return a company-aware, drill-down-ready management snapshot.

        Profit KPIs are sourced from posted journal items. Current stock value is
        sourced from the remaining value on Odoo 19 valued stock moves; when a
        warehouse is selected, that value is allocated to its positive internal
        quants using the current per-product valuation.
        """
        if not self.env.user.has_group(
            "globalheal_finance_control.group_globalheal_finance_user"
        ):
            raise AccessError(_("You are not allowed to view the finance dashboard."))

        options = options or {}
        company = self.env.company
        today = fields.Date.context_today(self)
        date_from, date_to, period = self._globalheal_dashboard_dates(options, today)
        warehouse = self._globalheal_dashboard_warehouse(options, company)
        currency = self._globalheal_dashboard_currency(options, company)

        MoveLine = self.env["account.move.line"].sudo().with_company(company)
        Move = self.sudo().with_company(company)
        Payment = self.env["account.payment"].sudo().with_company(company)
        Approval = self.env["globalheal.finance.approval"].sudo().with_company(company)
        LandedCost = self.env["stock.landed.cost"].sudo().with_company(company)
        Shipment = self.env["medical.import.shipment"].sudo().with_company(company)

        company_domain = [("company_id", "=", company.id)]
        period_domain = [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ]
        profit_lines = MoveLine.search(
            period_domain
            + [
                (
                    "account_id.account_type",
                    "in",
                    ("income", "income_other", "expense", "expense_direct_cost"),
                )
            ]
        )
        sales = -sum(
            profit_lines.filtered(
                lambda line: line.account_id.account_type == "income"
            ).mapped("balance")
        )
        other_income = -sum(
            profit_lines.filtered(
                lambda line: line.account_id.account_type == "income_other"
            ).mapped("balance")
        )
        cogs = sum(
            profit_lines.filtered(
                lambda line: line.account_id.account_type == "expense_direct_cost"
            ).mapped("balance")
        )
        operating_expenses = sum(
            profit_lines.filtered(
                lambda line: line.account_id.account_type == "expense"
            ).mapped("balance")
        )
        gross_profit = sales - cogs
        net_profit = sales + other_income - cogs - operating_expenses

        open_domain = company_domain + [
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
        ]
        receivables = MoveLine.search(
            open_domain + [("account_id.account_type", "=", "asset_receivable")]
        )
        payables = MoveLine.search(
            open_domain + [("account_id.account_type", "=", "liability_payable")]
        )
        overdue_receivables = receivables.filtered(
            lambda line: line.date_maturity and line.date_maturity < today
        )
        overdue_payables = payables.filtered(
            lambda line: line.date_maturity and line.date_maturity < today
        )

        liquidity_journals = self.env["account.journal"].sudo().search(
            company_domain + [("type", "in", ("cash", "bank"))]
        )
        journal_lines = MoveLine.search(
            company_domain
            + [
                ("parent_state", "=", "posted"),
                ("account_id", "in", liquidity_journals.default_account_id.ids),
            ]
        )
        cash_balance = sum(
            journal_lines.filtered(
                lambda line: line.move_id.journal_id.type == "cash"
            ).mapped("balance")
        )
        bank_balance = sum(
            journal_lines.filtered(
                lambda line: line.move_id.journal_id.type == "bank"
            ).mapped("balance")
        )

        inventory = self._globalheal_inventory_snapshot(
            company, today, warehouse=warehouse
        )
        ageing_receivable = self._globalheal_ageing(receivables, today, payable=False)
        ageing_payable = self._globalheal_ageing(payables, today, payable=True)
        trends = self._globalheal_profit_trends(
            profit_lines, date_from, date_to, period
        )
        categories = self._globalheal_category_margins(
            company, date_from, date_to, warehouse
        )
        top_debtors = self._globalheal_top_debtors(receivables, today)

        posted_payments = Payment.search(
            company_domain
            + [
                ("date", ">=", date_from),
                ("date", "<=", date_to),
                ("state", "in", ("in_process", "paid")),
            ]
        )
        landed_costs = LandedCost.search(
            company_domain + [("date", ">=", date_from), ("date", "<=", date_to)]
        )
        # The legacy shipment model has no company_id. Purchase-linked
        # shipments can still be scoped safely; unlinked records remain visible
        # for backwards compatibility until that model becomes company-aware.
        shipments = Shipment.search([]).filtered(
            lambda shipment: not shipment.purchase_id
            or shipment.purchase_id.company_id == company
        )
        actual_landed_cost = sum(
            sum(cost.cost_lines.mapped("price_unit")) for cost in landed_costs
        )
        shipment_estimate_fields = (
            "freight_cost",
            "insurance_cost",
            "customs_duty",
            "port_charges",
            "clearing_cost",
            "local_transport_cost",
            "quality_inspection_cost",
            "other_landed_cost",
        )
        estimated_import_cost = sum(
            sum(getattr(shipment, name, 0.0) or 0.0 for name in shipment_estimate_fields)
            for shipment in shipments.filtered(
                lambda shipment: (
                    not getattr(shipment, "order_date", False)
                    or date_from <= shipment.order_date <= date_to
                )
            )
        )

        due_7_receivable = receivables.filtered(
            lambda line: line.date_maturity
            and today <= line.date_maturity <= today + timedelta(days=7)
        )
        due_30_receivable = receivables.filtered(
            lambda line: line.date_maturity
            and today <= line.date_maturity <= today + timedelta(days=30)
        )
        due_7_payable = payables.filtered(
            lambda line: line.date_maturity
            and today <= line.date_maturity <= today + timedelta(days=7)
        )
        due_30_payable = payables.filtered(
            lambda line: line.date_maturity
            and today <= line.date_maturity <= today + timedelta(days=30)
        )

        alerts = self._globalheal_dashboard_alerts(
            company,
            today,
            Approval,
            Move,
            LandedCost,
            overdue_receivables,
            overdue_payables,
            inventory,
        )
        data = {
            "company_name": company.display_name,
            "currency_id": currency.id,
            "company_currency_id": company.currency_id.id,
            "currency_name": currency.name,
            "period": {
                "key": period,
                "date_from": fields.Date.to_string(date_from),
                "date_to": fields.Date.to_string(date_to),
                "label": "%s – %s"
                % (date_from.strftime("%d %b %Y"), date_to.strftime("%d %b %Y")),
            },
            "filters": {
                "warehouse_id": warehouse.id if warehouse else False,
                "warehouses": [
                    {"id": item.id, "name": item.display_name}
                    for item in self.env["stock.warehouse"]
                    .sudo()
                    .search(company_domain, order="name")
                ],
                "currencies": [
                    {"id": item.id, "name": item.name}
                    for item in self.env["res.currency"]
                    .sudo()
                    .search([("active", "=", True)], order="name")
                ],
            },
            "kpis": {
                "sales": sales,
                "gross_profit": gross_profit,
                "gross_margin": (gross_profit / sales * 100.0) if sales else 0.0,
                "net_profit": net_profit,
                "cash": cash_balance,
                "bank": bank_balance,
                "receivables": self._globalheal_residual(receivables),
                "overdue_receivables": self._globalheal_residual(
                    overdue_receivables
                ),
                "payables": self._globalheal_residual(payables, payable=True),
                "inventory_value": inventory["total_value"],
            },
            "profitability": {
                "sales": sales,
                "cogs": cogs,
                "gross_profit": gross_profit,
                "operating_expenses": operating_expenses,
                "other_income": other_income,
                "net_profit": net_profit,
                "trends": trends,
                "categories": categories,
            },
            "receivables": {
                "open": self._globalheal_residual(receivables),
                "overdue": self._globalheal_residual(overdue_receivables),
                "due_next_7": self._globalheal_residual(due_7_receivable),
                "due_next_30": self._globalheal_residual(due_30_receivable),
                "count": len(receivables),
                "ageing": ageing_receivable,
                "top_debtors": top_debtors,
            },
            "payables": {
                "open": self._globalheal_residual(payables, payable=True),
                "overdue": self._globalheal_residual(
                    overdue_payables, payable=True
                ),
                "due_next_7": self._globalheal_residual(
                    due_7_payable, payable=True
                ),
                "due_next_30": self._globalheal_residual(
                    due_30_payable, payable=True
                ),
                "count": len(payables),
                "ageing": ageing_payable,
            },
            "inventory": inventory,
            "imports": {
                "open_shipments": len(
                    shipments.filtered(
                        lambda shipment: shipment.state not in ("closed", "cancelled")
                    )
                ),
                "in_transit": len(
                    shipments.filtered(lambda shipment: shipment.state == "in_transit")
                ),
                "estimated_cost": estimated_import_cost,
                "actual_landed_cost": actual_landed_cost,
                "variance": actual_landed_cost - estimated_import_cost,
                "unallocated": sum(
                    sum(cost.cost_lines.mapped("price_unit"))
                    for cost in landed_costs.filtered(
                        lambda cost: cost.state == "draft"
                    )
                ),
            },
            "cash_flow": {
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
                "projected_30": cash_balance
                + bank_balance
                + self._globalheal_residual(due_30_receivable)
                - self._globalheal_residual(due_30_payable, payable=True),
            },
            "attention": {
                alert["key"]: alert["count"] for alert in alerts
            },
            "alerts": alerts,
            # Kept for compatibility with the original dashboard contract.
            "month": {
                "invoiced_sales": sales,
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
        if currency != company.currency_id:
            self._globalheal_convert_dashboard_values(
                data, company.currency_id, currency, company, date_to
            )
        return data

    @api.model
    def _globalheal_dashboard_dates(self, options, today):
        period = options.get("period") or "month"
        if period == "today":
            return today, today, period
        if period == "week":
            return today - timedelta(days=today.weekday()), today, period
        if period == "year":
            return today.replace(month=1, day=1), today, period
        if period == "custom":
            date_from = fields.Date.to_date(options.get("date_from")) or today
            date_to = fields.Date.to_date(options.get("date_to")) or today
            return min(date_from, date_to), max(date_from, date_to), period
        return today.replace(day=1), today, "month"

    @api.model
    def _globalheal_dashboard_warehouse(self, options, company):
        warehouse_id = int(options.get("warehouse_id") or 0)
        if not warehouse_id:
            return self.env["stock.warehouse"]
        return (
            self.env["stock.warehouse"]
            .sudo()
            .search(
                [("id", "=", warehouse_id), ("company_id", "=", company.id)],
                limit=1,
            )
        )

    @api.model
    def _globalheal_dashboard_currency(self, options, company):
        currency_id = int(options.get("currency_id") or 0)
        return (
            self.env["res.currency"].sudo().browse(currency_id).exists()
            or company.currency_id
        )

    @api.model
    def _globalheal_residual(self, lines, payable=False):
        amount = sum(lines.mapped("amount_residual"))
        return max(0.0, -amount if payable else amount)

    @api.model
    def _globalheal_ageing(self, lines, today, payable=False):
        buckets = {
            "not_due": 0.0,
            "1_30": 0.0,
            "31_60": 0.0,
            "61_90": 0.0,
            "over_90": 0.0,
        }
        for line in lines:
            amount = -line.amount_residual if payable else line.amount_residual
            amount = max(0.0, amount)
            days = (today - line.date_maturity).days if line.date_maturity else 0
            if not line.date_maturity or days <= 0:
                key = "not_due"
            elif days <= 30:
                key = "1_30"
            elif days <= 60:
                key = "31_60"
            elif days <= 90:
                key = "61_90"
            else:
                key = "over_90"
            buckets[key] += amount
        labels = {
            "not_due": "Not due",
            "1_30": "1–30 days",
            "31_60": "31–60 days",
            "61_90": "61–90 days",
            "over_90": "More than 90 days",
        }
        return [
            {"key": key, "label": labels[key], "amount": amount}
            for key, amount in buckets.items()
        ]

    @api.model
    def _globalheal_profit_trends(self, lines, date_from, date_to, period):
        weekly = period in ("today", "week") or (date_to - date_from).days <= 45
        grouped = defaultdict(
            lambda: {"sales": 0.0, "cogs": 0.0, "expenses": 0.0, "other": 0.0}
        )
        for line in lines:
            line_date = fields.Date.to_date(line.date)
            if weekly:
                start = line_date - timedelta(days=line_date.weekday())
                key = start.strftime("%d %b")
                sort_key = start
            else:
                key = line_date.strftime("%b %Y")
                sort_key = line_date.replace(day=1)
            item = grouped[(sort_key, key)]
            account_type = line.account_id.account_type
            if account_type == "income":
                item["sales"] -= line.balance
            elif account_type == "income_other":
                item["other"] -= line.balance
            elif account_type == "expense_direct_cost":
                item["cogs"] += line.balance
            elif account_type == "expense":
                item["expenses"] += line.balance
        result = []
        for (_sort, label), values in sorted(grouped.items()):
            gross = values["sales"] - values["cogs"]
            result.append(
                {
                    "label": label,
                    "sales": values["sales"],
                    "cogs": values["cogs"],
                    "gross_profit": gross,
                    "net_profit": gross + values["other"] - values["expenses"],
                    "margin": gross / values["sales"] * 100.0
                    if values["sales"]
                    else 0.0,
                }
            )
        return result

    @api.model
    def _globalheal_category_margins(
        self, company, date_from, date_to, warehouse
    ):
        domain = [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("move_id.move_type", "in", ("out_invoice", "out_refund")),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
            ("product_id", "!=", False),
            ("account_id.account_type", "=", "income"),
        ]
        lines = self.env["account.move.line"].sudo().search(domain)
        values = defaultdict(lambda: {"sales": 0.0, "cost": 0.0})
        for line in lines:
            category = (
                line.product_id.categ_id.display_name or "Uncategorized"
            )
            revenue = -line.balance
            sign = 1.0 if revenue >= 0 else -1.0
            values[category]["sales"] += revenue
            values[category]["cost"] += (
                abs(line.quantity) * line.product_id.standard_price * sign
            )
        result = []
        for category, item in values.items():
            profit = item["sales"] - item["cost"]
            result.append(
                {
                    "name": category,
                    "sales": item["sales"],
                    "cost": item["cost"],
                    "profit": profit,
                    "margin": profit / item["sales"] * 100.0
                    if item["sales"]
                    else 0.0,
                }
            )
        return sorted(result, key=lambda item: item["profit"], reverse=True)[:8]

    @api.model
    def _globalheal_top_debtors(self, lines, today):
        debtors = defaultdict(
            lambda: {"total": 0.0, "overdue": 0.0, "oldest": 0}
        )
        partners = {}
        for line in lines.filtered("partner_id"):
            partner = line.partner_id.commercial_partner_id
            partners[partner.id] = partner
            amount = max(0.0, line.amount_residual)
            debtors[partner.id]["total"] += amount
            if line.date_maturity and line.date_maturity < today:
                debtors[partner.id]["overdue"] += amount
                debtors[partner.id]["oldest"] = max(
                    debtors[partner.id]["oldest"],
                    (today - line.date_maturity).days,
                )
        return [
            {
                "id": partner_id,
                "name": partners[partner_id].display_name,
                **values,
            }
            for partner_id, values in sorted(
                debtors.items(), key=lambda item: item[1]["total"], reverse=True
            )[:8]
        ]

    @api.model
    def _globalheal_inventory_snapshot(self, company, today, warehouse=False):
        Quant = self.env["stock.quant"].sudo().with_company(company)
        StockMove = self.env["stock.move"].sudo().with_company(company)
        quant_domain = [
            ("company_id", "=", company.id),
            ("location_id.usage", "=", "internal"),
            ("quantity", ">", 0),
        ]
        if warehouse:
            quant_domain.append(("location_id", "child_of", warehouse.view_location_id.id))
        quants = Quant.search(quant_domain)
        product_ids = quants.product_id.ids
        valuation_moves = StockMove.search(
            [
                ("company_id", "=", company.id),
                ("product_id", "in", product_ids),
                ("remaining_qty", "=", True),
            ]
        )
        product_value = defaultdict(float)
        product_quantity = defaultdict(float)
        for move in valuation_moves:
            product_value[move.product_id.id] += move.remaining_value
            product_quantity[move.product_id.id] += move.remaining_qty
        unit_value = {
            product_id: (
                product_value[product_id] / product_quantity[product_id]
                if product_quantity[product_id]
                else 0.0
            )
            for product_id in product_ids
        }
        for product in quants.product_id:
            if not unit_value.get(product.id):
                unit_value[product.id] = product.standard_price

        expiry = {
            "expired": {"label": "Already expired", "quantity": 0.0, "value": 0.0},
            "30": {"label": "Within 30 days", "quantity": 0.0, "value": 0.0},
            "60": {"label": "31–60 days", "quantity": 0.0, "value": 0.0},
            "90": {"label": "61–90 days", "quantity": 0.0, "value": 0.0},
        }
        statuses = defaultdict(float)
        category_values = defaultdict(float)
        out_of_stock_count = self.env["product.product"].sudo().search_count(
            [
                ("company_id", "in", (False, company.id)),
                ("is_storable", "=", True),
                ("sale_ok", "=", True),
                ("qty_available", "<=", 0),
            ]
        )
        for quant in quants:
            value = quant.quantity * unit_value.get(quant.product_id.id, 0.0)
            category = (
                quant.product_id.categ_id.display_name or "Uncategorized"
            )
            category_values[category] += value
            lot = quant.lot_id
            if lot:
                status = getattr(lot, "quality_status", False)
                if status in ("quarantine", "sampling", "rejected", "recalled"):
                    statuses[status] += value
                expiration = fields.Date.to_date(lot.expiration_date)
                if expiration:
                    days = (expiration - today).days
                    if days < 0:
                        expiry["expired"]["quantity"] += quant.quantity
                        expiry["expired"]["value"] += value
                    elif days <= 30:
                        expiry["30"]["quantity"] += quant.quantity
                        expiry["30"]["value"] += value
                    elif days <= 60:
                        expiry["60"]["quantity"] += quant.quantity
                        expiry["60"]["value"] += value
                    elif days <= 90:
                        expiry["90"]["quantity"] += quant.quantity
                        expiry["90"]["value"] += value
        total_value = sum(
            quant.quantity * unit_value.get(quant.product_id.id, 0.0)
            for quant in quants
        )
        return {
            "total_value": total_value,
            "available_value": total_value
            - statuses["quarantine"]
            - statuses["sampling"]
            - statuses["rejected"]
            - statuses["recalled"],
            "quarantine_value": statuses["quarantine"] + statuses["sampling"],
            "rejected_value": statuses["rejected"],
            "recalled_value": statuses["recalled"],
            "expired_value": expiry["expired"]["value"],
            "near_expiry_value": expiry["30"]["value"],
            "out_of_stock_count": out_of_stock_count,
            "expiry": list(expiry.values()),
            "categories": [
                {"name": name, "value": value}
                for name, value in sorted(
                    category_values.items(), key=lambda item: item[1], reverse=True
                )[:8]
            ],
            "expired_lot_ids": quants.filtered(
                lambda quant: quant.lot_id.expiration_date
                and fields.Date.to_date(quant.lot_id.expiration_date) < today
            ).lot_id.ids,
            "near_expiry_lot_ids": quants.filtered(
                lambda quant: quant.lot_id.expiration_date
                and today
                <= fields.Date.to_date(quant.lot_id.expiration_date)
                <= today + timedelta(days=30)
            ).lot_id.ids,
            "valuation_basis": "Odoo 19 remaining valued stock moves",
        }

    @api.model
    def _globalheal_dashboard_alerts(
        self,
        company,
        today,
        Approval,
        Move,
        LandedCost,
        overdue_receivables,
        overdue_payables,
        inventory,
    ):
        company_domain = [("company_id", "=", company.id)]
        definitions = [
            {
                "key": "overdue_receivables",
                "label": "Customer invoices overdue",
                "count": len(overdue_receivables),
                "model": "account.move.line",
                "domain": [
                    ["company_id", "=", company.id],
                    ["account_id.account_type", "=", "asset_receivable"],
                    ["parent_state", "=", "posted"],
                    ["reconciled", "=", False],
                    ["date_maturity", "<", fields.Date.to_string(today)],
                ],
                "severity": "danger",
            },
            {
                "key": "vendor_bills_due",
                "label": "Vendor bills overdue",
                "count": len(overdue_payables),
                "model": "account.move.line",
                "domain": [
                    ["company_id", "=", company.id],
                    ["account_id.account_type", "=", "liability_payable"],
                    ["parent_state", "=", "posted"],
                    ["reconciled", "=", False],
                    ["date_maturity", "<", fields.Date.to_string(today)],
                ],
                "severity": "warning",
            },
            {
                "key": "expired_stock",
                "label": "Expired stock still available",
                "count": len(inventory["expired_lot_ids"]),
                "model": "stock.lot",
                "domain": [["id", "in", inventory["expired_lot_ids"]]],
                "severity": "danger",
            },
            {
                "key": "near_expiry_stock",
                "label": "Stock expiring within 30 days",
                "count": len(inventory["near_expiry_lot_ids"]),
                "model": "stock.lot",
                "domain": [["id", "in", inventory["near_expiry_lot_ids"]]],
                "severity": "warning",
            },
            {
                "key": "pending_finance_approvals",
                "label": "Payments waiting for approval",
                "count": Approval.search_count(
                    company_domain
                    + [("state", "=", "pending"), ("is_current", "=", True)]
                ),
                "model": "globalheal.finance.approval",
                "domain": [
                    ["company_id", "=", company.id],
                    ["state", "=", "pending"],
                    ["is_current", "=", True],
                ],
                "severity": "warning",
            },
            {
                "key": "draft_vendor_bills",
                "label": "Draft vendor bills",
                "count": Move.search_count(
                    company_domain
                    + [("move_type", "=", "in_invoice"), ("state", "=", "draft")]
                ),
                "model": "account.move",
                "domain": [
                    ["company_id", "=", company.id],
                    ["move_type", "=", "in_invoice"],
                    ["state", "=", "draft"],
                ],
                "severity": "info",
            },
            {
                "key": "draft_credit_notes",
                "label": "Draft customer credit notes",
                "count": Move.search_count(
                    company_domain
                    + [("move_type", "=", "out_refund"), ("state", "=", "draft")]
                ),
                "model": "account.move",
                "domain": [
                    ["company_id", "=", company.id],
                    ["move_type", "=", "out_refund"],
                    ["state", "=", "draft"],
                ],
                "severity": "info",
            },
            {
                "key": "draft_landed_costs",
                "label": "Landed cost not yet allocated",
                "count": LandedCost.search_count(
                    company_domain + [("state", "=", "draft")]
                ),
                "model": "stock.landed.cost",
                "domain": [
                    ["company_id", "=", company.id],
                    ["state", "=", "draft"],
                ],
                "severity": "warning",
            },
        ]
        return definitions

    @api.model
    def _globalheal_convert_dashboard_values(
        self, data, source, target, company, conversion_date
    ):
        rate = source._convert(1.0, target, company, conversion_date)

        def convert(mapping, keys):
            for key in keys:
                mapping[key] *= rate

        convert(
            data["kpis"],
            (
                "sales",
                "gross_profit",
                "net_profit",
                "cash",
                "bank",
                "receivables",
                "overdue_receivables",
                "payables",
                "inventory_value",
            ),
        )
        convert(
            data["profitability"],
            (
                "sales",
                "cogs",
                "gross_profit",
                "operating_expenses",
                "other_income",
                "net_profit",
            ),
        )
        for item in data["profitability"]["trends"]:
            convert(item, ("sales", "cogs", "gross_profit", "net_profit"))
        for item in data["profitability"]["categories"]:
            convert(item, ("sales", "cost", "profit"))
        for key in ("receivables", "payables"):
            convert(
                data[key],
                ("open", "overdue", "due_next_7", "due_next_30"),
            )
            for item in data[key]["ageing"]:
                item["amount"] *= rate
        for item in data["receivables"]["top_debtors"]:
            convert(item, ("total", "overdue"))
        convert(
            data["inventory"],
            (
                "total_value",
                "available_value",
                "quarantine_value",
                "rejected_value",
                "recalled_value",
                "expired_value",
                "near_expiry_value",
            ),
        )
        for item in data["inventory"]["expiry"]:
            item["value"] *= rate
        for item in data["inventory"]["categories"]:
            item["value"] *= rate
        convert(
            data["imports"],
            ("estimated_cost", "actual_landed_cost", "variance", "unallocated"),
        )
        convert(
            data["cash_flow"],
            ("customer_receipts", "supplier_payments", "projected_30"),
        )
        convert(
            data["month"],
            ("invoiced_sales", "customer_receipts", "supplier_payments"),
        )
