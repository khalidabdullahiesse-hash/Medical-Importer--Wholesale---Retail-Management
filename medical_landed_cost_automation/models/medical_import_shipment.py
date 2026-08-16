from collections import defaultdict

from odoo import _, Command, fields, models
from odoo.exceptions import ValidationError


class MedicalImportShipment(models.Model):
    _inherit = "medical.import.shipment"

    medical_landed_cost_ids = fields.One2many(
        "stock.landed.cost", "medical_import_shipment_id", copy=False
    )
    medical_landed_cost_count = fields.Integer(
        compute="_compute_medical_landed_cost_count"
    )
    medical_landed_cost_managed_by_finance = fields.Boolean(
        compute="_compute_medical_landed_cost_managed_by_finance"
    )

    def _compute_medical_landed_cost_count(self):
        for shipment in self:
            if "globalheal_landed_cost_ids" in shipment._fields:
                shipment.medical_landed_cost_count = len(
                    shipment.globalheal_landed_cost_ids
                )
            else:
                shipment.medical_landed_cost_count = len(
                    shipment.medical_landed_cost_ids
                )

    def _compute_medical_landed_cost_managed_by_finance(self):
        managed_by_finance = "globalheal_landed_cost_ids" in self._fields
        for shipment in self:
            shipment.medical_landed_cost_managed_by_finance = managed_by_finance

    def _medical_company_cost(self, amount):
        self.ensure_one()
        company = self.picking_id.company_id or self.env.company
        date = self.customs_clearance_date or self.arrival_date or fields.Date.context_today(self)
        return self.currency_id._convert(amount, company.currency_id, company, date)

    def _medical_prepare_landed_cost_lines(self):
        self.ensure_one()
        definitions = [
            ("freight_cost", "product_landed_cost_freight"),
            ("insurance_cost", "product_landed_cost_insurance"),
            ("customs_duty", "product_landed_cost_customs"),
            ("other_landed_cost", "product_landed_cost_other"),
        ]
        commands = []
        for field_name, xml_id in definitions:
            if not self[field_name]:
                continue
            product = self.env.ref(
                "medical_landed_cost_automation.%s" % xml_id
            ).product_variant_id
            commands.append(
                Command.create(
                    {
                        "name": product.display_name,
                        "product_id": product.id,
                        "price_unit": self._medical_company_cost(self[field_name]),
                        "split_method": product.product_tmpl_id.split_method_landed_cost,
                    }
                )
            )
        return commands

    def _medical_create_landed_cost(self):
        self.ensure_one()
        if "globalheal_landed_cost_ids" in self._fields:
            return self._globalheal_create_landed_cost()
        if self.state != "closed":
            raise ValidationError(
                _("Close the shipment first. Closing posts the linked receipt, "
                  "then landed cost can be calculated.")
            )
        if not self.picking_id or self.picking_id.state != "done":
            raise ValidationError(_("Complete the linked receipt before calculating landed cost."))
        self._prepare_import_product_costing()
        self._check_import_landed_cost_eligibility()
        existing = self.medical_landed_cost_ids.filtered(
            lambda cost: cost.state in ("draft", "done")
        )[:1]
        if existing:
            if existing.state == "draft":
                existing.compute_landed_cost()
                self._medical_refresh_product_cost_sheet(existing)
            return existing
        cost_lines = self._medical_prepare_landed_cost_lines()
        if not cost_lines:
            raise ValidationError(
                _("Enter freight, insurance, customs duty, or another import cost first.")
            )
        company = self.picking_id.company_id
        journal = company.lc_journal_id or self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "general")], limit=1
        )
        if not journal:
            raise ValidationError(
                _("Configure an Inventory Valuation / Landed Cost journal for %s.", company.display_name)
            )
        self.goods_value = sum(line.quantity * line.unit_price for line in self.line_ids)
        cost = self.env["stock.landed.cost"].with_company(company).create(
            {
                "medical_import_shipment_id": self.id,
                "company_id": company.id,
                "account_journal_id": journal.id,
                "picking_ids": [Command.set(self.picking_id.ids)],
                "description": _("Import costs for %s", self.display_name),
                "cost_lines": cost_lines,
            }
        )
        cost.compute_landed_cost()
        self._medical_refresh_product_cost_sheet(cost)
        self.message_post(
            body=_(
                "Draft landed cost %(cost)s was calculated automatically and is ready for accounting review.",
                cost=cost.display_name,
            )
        )
        return cost

    def _medical_refresh_product_cost_sheet(self, cost):
        self.ensure_one()
        company = cost.company_id
        quantities = defaultdict(float)
        for line in self.line_ids:
            quantities[line.product_id] += line.quantity
        charge_products = {
            self.env.ref("medical_landed_cost_automation.product_landed_cost_freight").product_variant_id: "medical_allocated_freight",
            self.env.ref("medical_landed_cost_automation.product_landed_cost_insurance").product_variant_id: "medical_allocated_insurance",
            self.env.ref("medical_landed_cost_automation.product_landed_cost_customs").product_variant_id: "medical_allocated_customs",
            self.env.ref("medical_landed_cost_automation.product_landed_cost_other").product_variant_id: "medical_allocated_other",
        }
        allocations = defaultdict(lambda: defaultdict(float))
        former_costs = defaultdict(float)
        seen_moves = set()
        for adjustment in cost.valuation_adjustment_lines:
            product = adjustment.product_id
            allocation_field = charge_products.get(adjustment.cost_line_id.product_id)
            if allocation_field:
                allocations[product][allocation_field] += adjustment.additional_landed_cost
            move_key = (product.id, adjustment.move_id.id)
            if move_key not in seen_moves:
                former_costs[product] += adjustment.former_cost
                seen_moves.add(move_key)
        for line in self.line_ids:
            share = line.quantity / quantities[line.product_id] if quantities[line.product_id] else 0.0
            goods_cost = former_costs[line.product_id] * share
            if not goods_cost:
                date = self.customs_clearance_date or self.arrival_date or cost.date
                goods_cost = self.currency_id._convert(
                    line.quantity * line.unit_price, company.currency_id, company, date
                )
            values = {
                "medical_goods_cost": goods_cost,
                "medical_cost_sheet_date": cost.date,
                "medical_landed_cost_id": cost.id,
            }
            for field_name in charge_products.values():
                values[field_name] = allocations[line.product_id][field_name] * share
            total = goods_cost + sum(values[field] for field in charge_products.values())
            values["medical_total_product_cost"] = total
            values["medical_unit_landed_cost"] = total / line.quantity if line.quantity else 0.0
            line.write(values)

    def _mark_closed_after_receipt(self):
        result = super()._mark_closed_after_receipt()
        if "globalheal_landed_cost_ids" in self._fields:
            return result
        for shipment in self.filtered(lambda item: item.state == "closed"):
            company = shipment.picking_id.company_id
            has_charges = any(
                shipment[field]
                for field in ("freight_cost", "insurance_cost", "customs_duty", "other_landed_cost")
            )
            if (
                company.medical_auto_create_shipment_landed_cost
                and has_charges
                and not shipment.medical_landed_cost_ids.filtered(
                    lambda cost: cost.state in ("draft", "done")
                )
            ):
                shipment.sudo()._medical_create_landed_cost()
        return result

    def action_create_medical_landed_cost(self):
        self.ensure_one()
        cost = self._medical_create_landed_cost()
        return {
            "type": "ir.actions.act_window",
            "name": _("Landed Cost"),
            "res_model": "stock.landed.cost",
            "res_id": cost.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_view_medical_landed_costs(self):
        self.ensure_one()
        if "globalheal_landed_cost_ids" in self._fields:
            return self.action_view_globalheal_landed_costs()
        return {
            "type": "ir.actions.act_window",
            "name": _("Landed Costs"),
            "res_model": "stock.landed.cost",
            "view_mode": "list,form",
            "domain": [("medical_import_shipment_id", "=", self.id)],
        }


class MedicalImportShipmentLine(models.Model):
    _inherit = "medical.import.shipment.line"

    medical_company_currency_id = fields.Many2one(
        "res.currency", string="Company Currency",
        related="shipment_id.picking_id.company_id.currency_id", readonly=True
    )
    medical_goods_cost = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_allocated_freight = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_allocated_insurance = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_allocated_customs = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_allocated_other = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_total_product_cost = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_unit_landed_cost = fields.Monetary(currency_field="medical_company_currency_id", readonly=True, copy=False)
    medical_landed_cost_id = fields.Many2one("stock.landed.cost", readonly=True, copy=False)
    medical_cost_sheet_date = fields.Date(readonly=True, copy=False)
