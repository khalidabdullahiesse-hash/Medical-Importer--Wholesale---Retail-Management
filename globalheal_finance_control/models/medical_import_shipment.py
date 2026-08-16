from collections import defaultdict

from odoo import _, Command, fields, models
from odoo.exceptions import ValidationError


class MedicalImportShipment(models.Model):
    _inherit = "medical.import.shipment"

    globalheal_landed_cost_ids = fields.One2many(
        "stock.landed.cost", "globalheal_import_shipment_id", copy=False
    )
    globalheal_landed_cost_count = fields.Integer(
        compute="_compute_globalheal_landed_cost_count"
    )

    def _compute_globalheal_landed_cost_count(self):
        for shipment in self:
            shipment.globalheal_landed_cost_count = len(
                shipment.globalheal_landed_cost_ids
            )

    def _globalheal_company_cost(self, amount):
        self.ensure_one()
        date = self.customs_clearance_date or self.arrival_date or fields.Date.context_today(self)
        company = self.picking_id.company_id or self.env.company
        return self.currency_id._convert(
            amount, company.currency_id, company, date
        )

    def _globalheal_prepare_cost_lines(self):
        self.ensure_one()
        values = [
            ("freight_cost", "product_landed_cost_freight"),
            ("insurance_cost", "product_landed_cost_insurance"),
            ("customs_duty", "product_landed_cost_customs"),
            ("other_landed_cost", "product_landed_cost_other"),
        ]
        cost_lines = []
        for field_name, xml_id in values:
            amount = self[field_name]
            if not amount:
                continue
            product = self.env.ref(
                "globalheal_finance_control.%s" % xml_id
            ).product_variant_id
            cost_lines.append(
                Command.create(
                    {
                        "name": product.display_name,
                        "product_id": product.id,
                        "price_unit": self._globalheal_company_cost(amount),
                        "split_method": product.product_tmpl_id.split_method_landed_cost,
                    }
                )
            )
        return cost_lines

    def _globalheal_create_landed_cost(self):
        self.ensure_one()
        if self.state != "closed":
            raise ValidationError(
                _("Close the shipment first. Closing posts the linked receipt "
                  "and calculates one draft landed cost for Finance.")
            )
        if not self.picking_id or self.picking_id.state != "done":
            raise ValidationError(
                _("Complete the linked import receipt before calculating landed cost.")
            )
        self._prepare_import_product_costing()
        self._check_import_landed_cost_eligibility()
        existing = self.globalheal_landed_cost_ids.filtered(
            lambda cost: cost.state in ("draft", "done")
        )[:1]
        if existing:
            if existing.state == "draft":
                existing.compute_landed_cost()
                self._globalheal_refresh_product_cost_sheet(existing)
            return existing

        cost_lines = self._globalheal_prepare_cost_lines()
        if not cost_lines:
            raise ValidationError(
                _("Enter freight, insurance, customs duty, or other landed cost first.")
            )
        self.goods_value = sum(
            line.quantity * line.unit_price for line in self.line_ids
        )
        company = self.picking_id.company_id
        journal = company.lc_journal_id or self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "general")], limit=1
        )
        if not journal:
            raise ValidationError(
                _("Configure an Inventory Valuation / Landed Cost journal for %s.", company.display_name)
            )
        landed_cost = self.env["stock.landed.cost"].with_company(company).create(
            {
                "globalheal_import_shipment_id": self.id,
                "company_id": company.id,
                "account_journal_id": journal.id,
                "picking_ids": [Command.set(self.picking_id.ids)],
                "description": _("Import costs for %s", self.display_name),
                "globalheal_finance_request_reason": _(
                    "Automated landed-cost allocation for import shipment %s",
                    self.display_name,
                ),
                "cost_lines": cost_lines,
            }
        )
        landed_cost.compute_landed_cost()
        self._globalheal_refresh_product_cost_sheet(landed_cost)
        self.message_post(
            body=_(
                "Draft landed cost %(cost)s was calculated automatically for Finance review.",
                cost=landed_cost.display_name,
            )
        )
        return landed_cost

    def _globalheal_refresh_product_cost_sheet(self, landed_cost):
        """Snapshot Odoo's exact accounting allocation on each shipment line."""
        self.ensure_one()
        company = landed_cost.company_id
        product_quantities = defaultdict(float)
        for line in self.line_ids:
            product_quantities[line.product_id] += line.quantity

        charge_products = {
            self.env.ref("globalheal_finance_control.product_landed_cost_freight").product_variant_id: "globalheal_allocated_freight",
            self.env.ref("globalheal_finance_control.product_landed_cost_insurance").product_variant_id: "globalheal_allocated_insurance",
            self.env.ref("globalheal_finance_control.product_landed_cost_customs").product_variant_id: "globalheal_allocated_customs",
            self.env.ref("globalheal_finance_control.product_landed_cost_other").product_variant_id: "globalheal_allocated_other",
        }
        allocations = defaultdict(lambda: defaultdict(float))
        former_costs = defaultdict(float)
        seen_moves = set()
        for adjustment in landed_cost.valuation_adjustment_lines:
            product = adjustment.product_id
            field_name = charge_products.get(adjustment.cost_line_id.product_id)
            if field_name:
                allocations[product][field_name] += adjustment.additional_landed_cost
            move_key = (product.id, adjustment.move_id.id)
            if move_key not in seen_moves:
                former_costs[product] += adjustment.former_cost
                seen_moves.add(move_key)

        for line in self.line_ids:
            total_product_qty = product_quantities[line.product_id]
            share = line.quantity / total_product_qty if total_product_qty else 0.0
            goods_cost = former_costs[line.product_id] * share
            if not goods_cost:
                date = self.customs_clearance_date or self.arrival_date or landed_cost.date
                goods_cost = self.currency_id._convert(
                    line.quantity * line.unit_price, company.currency_id, company, date
                )
            values = {
                "globalheal_goods_cost": goods_cost,
                "globalheal_cost_sheet_date": landed_cost.date,
                "globalheal_landed_cost_id": landed_cost.id,
            }
            for field_name in charge_products.values():
                values[field_name] = allocations[line.product_id][field_name] * share
            total = goods_cost + sum(values[field] for field in charge_products.values())
            values["globalheal_total_product_cost"] = total
            values["globalheal_unit_landed_cost"] = (
                total / line.quantity if line.quantity else 0.0
            )
            line.write(values)

    def _mark_closed_after_receipt(self):
        result = super()._mark_closed_after_receipt()
        for shipment in self.filtered(lambda record: record.state == "closed"):
            company = shipment.picking_id.company_id
            has_import_charges = any(
                shipment[field]
                for field in ("freight_cost", "insurance_cost", "customs_duty", "other_landed_cost")
            )
            if (
                company.globalheal_auto_create_shipment_landed_cost
                and has_import_charges
                and not shipment.globalheal_landed_cost_ids.filtered(
                    lambda cost: cost.state in ("draft", "done")
                )
            ):
                shipment.sudo()._globalheal_create_landed_cost()
        return result

    def action_create_globalheal_landed_cost(self):
        self.ensure_one()
        landed_cost = self._globalheal_create_landed_cost()
        return {
            "type": "ir.actions.act_window",
            "name": _("Landed Cost"),
            "res_model": "stock.landed.cost",
            "res_id": landed_cost.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_view_globalheal_landed_costs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Landed Costs"),
            "res_model": "stock.landed.cost",
            "view_mode": "list,form",
            "domain": [("globalheal_import_shipment_id", "=", self.id)],
            "context": {"default_globalheal_import_shipment_id": self.id},
        }


class MedicalImportShipmentLine(models.Model):
    _inherit = "medical.import.shipment.line"

    company_currency_id = fields.Many2one(
        "res.currency",
        string="Company Currency",
        related="shipment_id.picking_id.company_id.currency_id",
        readonly=True,
    )
    globalheal_goods_cost = fields.Monetary(
        string="Goods Cost", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_allocated_freight = fields.Monetary(
        string="Freight", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_allocated_insurance = fields.Monetary(
        string="Insurance", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_allocated_customs = fields.Monetary(
        string="Customs", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_allocated_other = fields.Monetary(
        string="Other Cost", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_total_product_cost = fields.Monetary(
        string="Total Landed Cost", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_unit_landed_cost = fields.Monetary(
        string="Landed Cost / Unit", currency_field="company_currency_id", readonly=True, copy=False
    )
    globalheal_landed_cost_id = fields.Many2one(
        "stock.landed.cost", string="Landed Cost Document", readonly=True, copy=False
    )
    globalheal_cost_sheet_date = fields.Date(readonly=True, copy=False)
