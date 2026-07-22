from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    @api.model
    def get_medical_purchase_dashboard(self):
        """Return current-company purchasing KPIs for the Purchase Home action."""
        company = self.env.company
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        month_start = today.replace(day=1)

        orders = self.sudo().with_company(company)
        pickings = self.env["stock.picking"].sudo().with_company(company)
        partners = self.env["res.partner"].sudo().with_company(company)
        order_lines = self.env["purchase.order.line"].sudo().with_company(company)

        company_domain = [("company_id", "=", company.id)]
        rfq_domain = company_domain + [("state", "in", ("draft", "sent"))]
        confirmed_domain = company_domain + [("state", "in", ("purchase", "done"))]
        open_receipt_domain = company_domain + [
            ("picking_type_code", "=", "incoming"),
            ("state", "not in", ("done", "cancel")),
            ("purchase_id", "!=", False),
        ]
        late_receipt_domain = open_receipt_domain + [("scheduled_date", "<", now)]

        open_receipts = pickings.search(open_receipt_domain)
        late_receipts = pickings.search(late_receipt_domain)
        pending_order_ids = list(set(open_receipts.mapped("purchase_id").ids))
        late_order_ids = list(set(late_receipts.mapped("purchase_id").ids))

        confirmed_this_month = orders.search(
            confirmed_domain + [("date_approve", ">=", fields.Date.to_string(month_start))]
        )
        purchase_total = sum(
            order.currency_id._convert(
                order.amount_total,
                company.currency_id,
                company,
                fields.Date.to_date(order.date_approve or order.date_order) or today,
            )
            for order in confirmed_this_month
        )
        confirmed_count = len(confirmed_this_month)

        purchased_product_ids = set(
            order_lines.search(
                [("order_id.company_id", "=", company.id), ("order_id.state", "in", ("purchase", "done"))]
            ).mapped("product_id").ids
        )

        recent = orders.search(company_domain, order="date_order desc, id desc", limit=8)
        state_labels = dict(self._fields["state"].selection)

        return {
            "company_id": company.id,
            "company_name": company.display_name,
            "date_label": today.strftime("%B %Y"),
            "server_now": fields.Datetime.to_string(now),
            "month_start": fields.Date.to_string(month_start),
            "currency": {
                "symbol": company.currency_id.symbol or company.currency_id.name,
                "position": company.currency_id.position,
                "decimal_places": company.currency_id.decimal_places,
            },
            "attention": {
                "rfqs_to_send": orders.search_count(company_domain + [("state", "=", "draft")]),
                "rfqs_awaiting_reply": orders.search_count(company_domain + [("state", "=", "sent")]),
                "late_receipts": len(late_receipts),
                "orders_to_bill": orders.search_count(
                    confirmed_domain + [("invoice_status", "=", "to invoice")]
                ),
            },
            "overview": {
                "vendors": partners.search_count(
                    [
                        ("supplier_rank", ">", 0),
                        ("active", "=", True),
                        ("company_id", "in", (False, company.id)),
                    ]
                ),
                "rfqs_this_month": orders.search_count(
                    rfq_domain + [("date_order", ">=", fields.Date.to_string(month_start))]
                ),
                "purchase_orders_this_month": confirmed_count,
                "purchase_total_this_month": purchase_total,
                "products_purchased": len(purchased_product_ids),
                "average_order_value": purchase_total / confirmed_count if confirmed_count else 0,
                "pending_receipts": len(open_receipts),
            },
            "orders": {
                "draft": orders.search_count(company_domain + [("state", "=", "draft")]),
                "sent": orders.search_count(company_domain + [("state", "=", "sent")]),
                "purchase": orders.search_count(company_domain + [("state", "=", "purchase")]),
                "done": orders.search_count(company_domain + [("state", "=", "done")]),
                "cancel": orders.search_count(company_domain + [("state", "=", "cancel")]),
            },
            "fulfilment": {
                "waiting_receipts": len(open_receipts),
                "late_receipts": len(late_receipts),
                "orders_pending_receipt": len(pending_order_ids),
                "orders_to_bill": orders.search_count(
                    confirmed_domain + [("invoice_status", "=", "to invoice")]
                ),
                "fully_billed": orders.search_count(
                    confirmed_domain + [("invoice_status", "=", "invoiced")]
                ),
            },
            "queue_ids": {
                "pending_receipt_orders": pending_order_ids,
                "late_receipt_orders": late_order_ids,
                "purchased_products": list(purchased_product_ids),
            },
            "recent_orders": [
                {
                    "id": order.id,
                    "name": order.name,
                    "vendor": order.partner_id.display_name,
                    "order_date": fields.Datetime.to_string(order.date_order),
                    "expected_date": fields.Datetime.to_string(order.date_planned),
                    "amount": order.amount_total,
                    "currency_symbol": order.currency_id.symbol or order.currency_id.name,
                    "currency_position": order.currency_id.position,
                    "currency_decimal_places": order.currency_id.decimal_places,
                    "state": state_labels.get(order.state, order.state),
                    "state_key": order.state,
                }
                for order in recent
            ],
        }
