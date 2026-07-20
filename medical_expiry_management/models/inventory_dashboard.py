from odoo import api, fields, models


class StockPickingInventoryDashboard(models.Model):
    _inherit = "stock.picking"

    @api.model
    def get_medical_inventory_dashboard(self):
        """Return current-company stock health and warehouse operation KPIs."""
        company = self.env.company
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        expiry_deadline = fields.Date.add(today, days=30)

        pickings = self.sudo().with_company(company)
        quants = self.env["stock.quant"].sudo().with_company(company)
        lots = self.env["stock.lot"].sudo().with_company(company)
        locations = self.env["stock.location"].sudo().with_company(company)
        warehouses = self.env["stock.warehouse"].sudo().with_company(company)

        company_domain = [("company_id", "=", company.id)]
        quant_domain = company_domain + [
            ("location_id.usage", "=", "internal"),
            ("quantity", ">", 0),
        ]
        stocked_quants = quants.search(quant_domain)
        stocked_lot_ids = set(stocked_quants.mapped("lot_id").ids)
        stocked_lots = lots.browse(stocked_lot_ids)

        expired_lots = stocked_lots.filtered(
            lambda lot: lot.expiration_date
            and fields.Date.to_date(lot.expiration_date) < today
        )
        expiring_lots = stocked_lots.filtered(
            lambda lot: lot.expiration_date
            and today <= fields.Date.to_date(lot.expiration_date) <= expiry_deadline
        )
        quarantine_lots = stocked_lots.filtered(
            lambda lot: lot.quality_status in ("quarantine", "sampling")
        )

        open_domain = company_domain + [("state", "not in", ("done", "cancel"))]
        late_domain = open_domain + [("scheduled_date", "<", now)]
        incoming_domain = open_domain + [("picking_type_code", "=", "incoming")]
        outgoing_domain = open_domain + [("picking_type_code", "=", "outgoing")]
        internal_domain = open_domain + [("picking_type_code", "=", "internal")]

        recent = pickings.search(
            company_domain,
            order="scheduled_date desc, id desc",
            limit=8,
        )
        state_labels = dict(self._fields["state"].selection)

        return {
            "company_name": company.display_name,
            "date_label": today.strftime("%B %Y"),
            "today": fields.Date.to_string(today),
            "server_now": fields.Datetime.to_string(now),
            "expiry_deadline": fields.Date.to_string(expiry_deadline),
            "attention": {
                "expired_lots": len(expired_lots),
                "expiring_lots": len(expiring_lots),
                "quarantine_lots": len(quarantine_lots),
                "late_transfers": pickings.search_count(late_domain),
            },
            "inventory": {
                "stocked_products": len(set(stocked_quants.mapped("product_id").ids)),
                "on_hand_units": sum(stocked_quants.mapped("quantity")),
                "available_units": sum(stocked_quants.mapped("available_quantity")),
                "warehouses": warehouses.search_count(company_domain),
                "lots_in_stock": len(stocked_lot_ids),
                "internal_locations": locations.search_count(
                    company_domain + [("usage", "=", "internal")]
                ),
                "cold_chain_products": len(
                    set(
                        stocked_quants.filtered(
                            lambda quant: quant.product_id.cold_chain
                        ).mapped("product_id").ids
                    )
                ),
            },
            "operations": {
                "receipts_waiting": pickings.search_count(
                    incoming_domain + [("state", "in", ("draft", "waiting", "confirmed"))]
                ),
                "receipts_ready": pickings.search_count(
                    incoming_domain + [("state", "=", "assigned")]
                ),
                "deliveries_waiting": pickings.search_count(
                    outgoing_domain + [("state", "in", ("draft", "waiting", "confirmed"))]
                ),
                "deliveries_ready": pickings.search_count(
                    outgoing_domain + [("state", "=", "assigned")]
                ),
                "internal_transfers": pickings.search_count(internal_domain),
                "late_receipts": pickings.search_count(incoming_domain + [("scheduled_date", "<", now)]),
                "late_deliveries": pickings.search_count(outgoing_domain + [("scheduled_date", "<", now)]),
            },
            "quality": {
                status: len(stocked_lots.filtered(lambda lot, key=status: lot.quality_status == key))
                for status in ("released", "quarantine", "rejected", "recalled")
            },
            "queue_ids": {
                "expired_lots": expired_lots.ids,
                "expiring_lots": expiring_lots.ids,
                "quarantine_lots": quarantine_lots.ids,
                "released_lots": stocked_lots.filtered(
                    lambda lot: lot.quality_status == "released"
                ).ids,
                "rejected_lots": stocked_lots.filtered(
                    lambda lot: lot.quality_status == "rejected"
                ).ids,
                "recalled_lots": stocked_lots.filtered(
                    lambda lot: lot.quality_status == "recalled"
                ).ids,
            },
            "recent_transfers": [
                {
                    "id": picking.id,
                    "name": picking.name,
                    "operation": picking.picking_type_id.display_name,
                    "source": picking.location_id.display_name,
                    "destination": picking.location_dest_id.display_name,
                    "scheduled_date": fields.Datetime.to_string(picking.scheduled_date),
                    "state": state_labels.get(picking.state, picking.state),
                    "state_key": picking.state,
                }
                for picking in recent
            ],
        }
