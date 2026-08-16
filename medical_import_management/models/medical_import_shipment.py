from datetime import datetime, time

from odoo import _, Command, api, fields, models
from odoo.exceptions import UserError


class MedicalImportShipment(models.Model):
    _inherit = "medical.import.shipment"

    purchase_id = fields.Many2one(
        "purchase.order",
        string="Linked Purchase Order",
        copy=False,
        index=True,
        ondelete="restrict",
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Purchase Order",
        readonly=True,
        copy=False,
        index=True,
        ondelete="restrict",
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        related="supplier_id",
        readonly=False,
        store=True,
    )
    order_date = fields.Date(readonly=True)
    expected_date = fields.Date(readonly=True)
    goods_value = fields.Monetary(
        compute="_compute_goods_value",
        currency_field="currency_id",
        store=True,
        readonly=True,
    )
    landed_costs_confirmed = fields.Boolean(
        string="Import Costs Confirmed",
        copy=False,
        tracking=True,
        help=(
            "Confirm that freight, insurance, customs duty, and other import "
            "costs are complete. Leave a cost at zero only when no such charge applies."
        ),
    )
    is_manual_override = fields.Boolean(
        string="Override PO Lines",
        help="Allow shipment products and quantities to differ from the purchase order.",
    )
    picking_id = fields.Many2one(
        "stock.picking",
        string="Receipt",
        copy=False,
        ondelete="restrict",
    )

    _purchase_unique = models.Constraint(
        "UNIQUE(purchase_id)",
        "A purchase order can only have one medical import shipment.",
    )
    _purchase_order_unique = models.Constraint(
        "UNIQUE(purchase_order_id)",
        "A purchase order can only have one medical import shipment.",
    )
    _picking_unique = models.Constraint(
        "UNIQUE(picking_id)",
        "A receipt can only be linked to one medical import shipment.",
    )

    @api.depends("line_ids.quantity", "line_ids.unit_price")
    def _compute_goods_value(self):
        for shipment in self:
            shipment.goods_value = sum(
                line.quantity * line.unit_price for line in shipment.line_ids
            )

    @api.model
    def _known_landed_cost_products(self):
        """Return configured landed-cost products without requiring either add-on."""
        products = self.env["product.product"]
        for xml_id in (
            "globalheal_finance_control.product_landed_cost_freight",
            "globalheal_finance_control.product_landed_cost_insurance",
            "globalheal_finance_control.product_landed_cost_customs",
            "globalheal_finance_control.product_landed_cost_other",
            "medical_landed_cost_automation.product_landed_cost_freight",
            "medical_landed_cost_automation.product_landed_cost_insurance",
            "medical_landed_cost_automation.product_landed_cost_customs",
            "medical_landed_cost_automation.product_landed_cost_other",
        ):
            template = self.env.ref(xml_id, raise_if_not_found=False)
            if template:
                products |= template.product_variant_id
        return products

    @api.model
    def _automatic_values_for_purchase(self, purchase):
        planned_dates = purchase.order_line.filtered(
            lambda line: not line.display_type and line.date_planned
        ).mapped("date_planned")
        expected_date = fields.Date.to_date(min(planned_dates)) if planned_dates else False
        values = {
            "supplier_id": purchase.partner_id.id,
            "currency_id": purchase.currency_id.id,
            "order_date": fields.Date.to_date(purchase.date_order),
            "expected_date": expected_date,
        }
        if expected_date:
            values["expected_arrival_date"] = expected_date

        cost_fields = (
            (
                "freight_cost",
                "globalheal_finance_control.product_landed_cost_freight",
                "medical_landed_cost_automation.product_landed_cost_freight",
            ),
            (
                "insurance_cost",
                "globalheal_finance_control.product_landed_cost_insurance",
                "medical_landed_cost_automation.product_landed_cost_insurance",
            ),
            (
                "customs_duty",
                "globalheal_finance_control.product_landed_cost_customs",
                "medical_landed_cost_automation.product_landed_cost_customs",
            ),
            (
                "other_landed_cost",
                "globalheal_finance_control.product_landed_cost_other",
                "medical_landed_cost_automation.product_landed_cost_other",
            ),
        )
        for field_name, *xml_ids in cost_fields:
            product_ids = {
                template.product_variant_id.id
                for template in (
                    self.env.ref(xml_id, raise_if_not_found=False)
                    for xml_id in xml_ids
                )
                if template
            }
            if product_ids:
                values[field_name] = sum(
                    line.price_subtotal
                    for line in purchase.order_line
                    if not line.display_type and line.product_id.id in product_ids
                )
        return values

    @api.model
    def _line_commands_for_purchase(self, purchase):
        """Build shipment products directly from the selected purchase order."""
        landed_cost_products = self._known_landed_cost_products()
        return [
            Command.create(
                {
                    "product_id": line.product_id.id,
                    "quantity": line.product_qty,
                    "unit_price": line.price_unit,
                    "uom_id": line.product_uom_id.id,
                }
            )
            for line in purchase.order_line
            if not line.display_type and line.product_id not in landed_cost_products
        ]

    @api.model
    def _receipt_for_purchase(self, purchase):
        receipts = purchase.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
        )
        return receipts.filtered(lambda picking: picking.state != "cancel")[:1] or receipts[:1]

    def _auto_link_purchase_receipt(self):
        """Populate the canonical PO and receipt from either purchase field."""
        for shipment in self:
            purchase = shipment.purchase_order_id or shipment.purchase_id
            if not purchase and len(shipment.purchase_order_ids) == 1:
                purchase = shipment.purchase_order_ids

            if not purchase:
                continue

            existing = self.search(
                [
                    ("id", "!=", shipment.id),
                    ("purchase_id", "=", purchase.id),
                ],
                limit=1,
            )
            if existing:
                raise UserError(
                    _(
                        "Purchase Order %(purchase)s is already linked to shipment "
                        "%(shipment)s. Open that shipment instead of creating a "
                        "duplicate.",
                        purchase=purchase.display_name,
                        shipment=existing.display_name,
                    )
                )

            values = {}
            if not shipment.purchase_id:
                values["purchase_id"] = purchase.id
            if not shipment.purchase_order_id:
                values["purchase_order_id"] = purchase.id
            if purchase not in shipment.purchase_order_ids:
                values["purchase_order_ids"] = [Command.link(purchase.id)]

            receipts = purchase.picking_ids.filtered(
                lambda picking: picking.picking_type_code == "incoming"
            )
            if shipment.picking_id not in receipts:
                receipt = self._receipt_for_purchase(purchase)
                values["picking_id"] = receipt.id if receipt else False

            if values:
                shipment.with_context(skip_shipment_auto_link=True).write(values)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get("partner_id"):
                values.setdefault("supplier_id", values["partner_id"])
            purchase_id = values.get("purchase_order_id") or values.get("purchase_id")
            if purchase_id:
                purchase = self.env["purchase.order"].browse(purchase_id)
                values.setdefault("purchase_order_id", purchase_id)
                values.setdefault("purchase_id", purchase_id)
                for field_name, value in self._automatic_values_for_purchase(
                    purchase
                ).items():
                    values.setdefault(field_name, value)
                if "line_ids" not in values:
                    values["line_ids"] = self._line_commands_for_purchase(purchase)
        shipments = super(
            MedicalImportShipment,
            self.with_context(skip_po_line_match=True),
        ).create(vals_list)
        shipments._auto_link_purchase_receipt()
        shipments.line_ids._check_purchase_order_lines()
        return shipments

    def write(self, vals):
        if (
            len(self) == 1
            and "line_ids" not in vals
            and (vals.get("purchase_order_id") or vals.get("purchase_id"))
            and not vals.get("is_manual_override", self.is_manual_override)
        ):
            purchase = self.env["purchase.order"].browse(
                vals.get("purchase_order_id") or vals.get("purchase_id")
            )
            automatic_values = self._automatic_values_for_purchase(purchase)
            automatic_values.update(vals)
            automatic_values["line_ids"] = [
                Command.clear(),
                *self._line_commands_for_purchase(purchase),
            ]
            automatic_values["landed_costs_confirmed"] = False
            vals = automatic_values
        if "purchase_order_id" in vals:
            vals.setdefault("purchase_id", vals["purchase_order_id"])
        elif "purchase_id" in vals:
            vals.setdefault("purchase_order_id", vals["purchase_id"])
        result = super().write(vals)
        if (
            not self.env.context.get("skip_shipment_auto_link")
            and {"purchase_id", "purchase_order_id", "purchase_order_ids"}.intersection(vals)
        ):
            self._auto_link_purchase_receipt()
        return result

    @api.onchange("purchase_id")
    def _onchange_purchase_id_link_receipt(self):
        for shipment in self:
            if shipment.purchase_id:
                automatic_values = self._automatic_values_for_purchase(
                    shipment.purchase_id
                )
                shipment.purchase_order_id = shipment.purchase_id
                shipment.purchase_order_ids = [Command.set(shipment.purchase_id.ids)]
                shipment.picking_id = self._receipt_for_purchase(shipment.purchase_id)
                for field_name, value in automatic_values.items():
                    shipment[field_name] = value
                shipment.landed_costs_confirmed = False
                if not shipment.is_manual_override:
                    shipment.line_ids = [
                        Command.clear(),
                        *self._line_commands_for_purchase(shipment.purchase_id),
                    ]

    def _prepare_tracked_receipt_lines(self, picking):
        """Create inventory lots and receipt lines from shipment batch details."""
        self.ensure_one()
        Lot = self.env["stock.lot"]
        MoveLine = self.env["stock.move.line"]
        tracked_lines = self.line_ids.filtered(
            lambda item: item.product_id.tracking != "none"
        )
        tracked_moves = picking.move_ids.filtered(
            lambda move: move.state not in ("done", "cancel")
            and move.product_id in tracked_lines.product_id
        )
        tracked_moves.move_line_ids.unlink()

        for line in tracked_lines:
            if not line.batch_number or not line.expiry_date:
                raise UserError(
                    _(
                        "Enter a batch/serial number and expiry date for %(product)s "
                        "before closing the shipment.",
                        product=line.product_id.display_name,
                    )
                )

            moves = picking.move_ids.filtered(
                lambda move: move.state not in ("done", "cancel")
                and move.product_id == line.product_id
            )
            if not moves:
                raise UserError(
                    _(
                        "No receipt move was found for shipment product %s.",
                        line.product_id.display_name,
                    )
                )
            move = moves[:1]
            lot = Lot.search(
                [
                    ("name", "=", line.batch_number),
                    ("product_id", "=", line.product_id.id),
                    ("company_id", "=", picking.company_id.id),
                ],
                limit=1,
            )
            expiration_datetime = datetime.combine(line.expiry_date, time.max)
            lot_values = {
                "product_id": line.product_id.id,
                "name": line.batch_number,
                "company_id": picking.company_id.id,
                "manufacturing_date": line.manufacturing_date,
                "expiration_date": expiration_datetime,
                "supplier_batch_number": line.batch_number,
                "import_shipment_id": self.id,
            }
            if lot:
                lot.write(lot_values)
            else:
                lot = Lot.create(lot_values)

            MoveLine.create(
                {
                    "move_id": move.id,
                    "picking_id": picking.id,
                    "product_id": line.product_id.id,
                    "product_uom_id": line.uom_id.id,
                    "location_id": picking.location_id.id,
                    "location_dest_id": picking.location_dest_id.id,
                    "lot_id": lot.id,
                    "quantity": line.quantity,
                    "picked": True,
                }
            )
            move.picked = True

    def action_view_purchase_order(self):
        self.ensure_one()
        purchase = self.purchase_order_id or self.purchase_id
        if not purchase:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Purchase Order"),
            "res_model": "purchase.order",
            "view_mode": "form",
            "res_id": purchase.id,
        }

    @api.constrains("is_manual_override", "purchase_order_id", "line_ids")
    def _check_lines_when_override_is_disabled(self):
        if not self.env.context.get("skip_po_line_match"):
            self.line_ids._check_purchase_order_lines()

    def action_link_purchase_receipt(self):
        self._auto_link_purchase_receipt()
        return True

    def _missing_stage_data(self, target_state):
        self.ensure_one()
        requirements = {
            "in_transit": (
                ("purchase_id", _("Linked Purchase Order")),
                ("picking_id", _("Receipt")),
                ("supplier_id", _("Supplier")),
                ("currency_id", _("Currency")),
                ("country_of_origin_id", _("Country of Origin")),
                ("transport_mode", _("Transport Mode")),
                ("airway_bill", _("AWB / Bill of Lading")),
                ("freight_forwarder_id", _("Freight Forwarder")),
                ("departure_date", _("Departure Date")),
                ("expected_arrival_date", _("Expected Arrival Date")),
                ("commercial_invoice", _("Commercial Invoice")),
                ("document_ids", _("Supporting Compliance Document")),
                ("line_ids", _("Shipment Products")),
            ),
            "customs": (
                ("arrival_date", _("Arrival Date")),
                ("clearing_agent_id", _("Clearing Agent")),
                ("import_permit_number", _("Import Permit Number")),
                ("permit_issue_date", _("Permit Issue Date")),
                ("permit_expiry_date", _("Permit Expiry Date")),
            ),
            "quarantine": (
                ("customs_entry_number", _("Customs Entry Number")),
                ("customs_clearance_date", _("Customs Clearance Date")),
                ("landed_costs_confirmed", _("Import Costs Confirmed")),
            ),
        }
        stage_order = ("in_transit", "customs", "quarantine", "released")
        missing = []
        for stage in stage_order[: stage_order.index(target_state) + 1]:
            missing.extend(
                label for field_name, label in requirements.get(stage, ())
                if not self[field_name]
            )

        if target_state in stage_order:
            for index, line in enumerate(self.line_ids, start=1):
                product = line.product_id.display_name or _("Line %s", index)
                if line.quantity <= 0:
                    missing.append(_("%s: positive quantity", product))
                if line.unit_price <= 0:
                    missing.append(_("%s: positive unit price", product))
                if not line.uom_id:
                    missing.append(_("%s: unit of measure", product))

        if target_state == "released":
            for index, line in enumerate(self.line_ids, start=1):
                product = line.product_id.display_name or _("Line %s", index)
                if not line.batch_number:
                    missing.append(_("%s: batch/serial number", product))
                if not line.manufacturing_date:
                    missing.append(_("%s: manufacturing/issue date", product))
                if not line.expiry_date:
                    missing.append(_("%s: expiry date", product))
                if not line.coa_received:
                    missing.append(_("%s: CoA received", product))
                if not line.registration_verified:
                    missing.append(_("%s: registration verified", product))
            if self.cold_chain:
                if self.min_temperature >= self.max_temperature:
                    missing.append(_("Valid cold-chain minimum and maximum temperatures"))
                if self.temperature_excursion:
                    missing.append(_("Resolve the recorded temperature excursion"))
        return missing

    def _validate_stage_transition(self, target_state):
        for shipment in self:
            missing = shipment._missing_stage_data(target_state)
            if missing:
                raise UserError(
                    _(
                        "Shipment %(shipment)s cannot move to %(stage)s.\n\n"
                        "Complete these important items:\n- %(items)s",
                        shipment=shipment.display_name,
                        stage=dict(shipment._fields["state"].selection).get(
                            target_state, target_state
                        ),
                        items="\n- ".join(missing),
                    )
                )
            shipment.line_ids._check_medical_date_order()
            if (
                shipment.departure_date
                and shipment.expected_arrival_date
                and shipment.expected_arrival_date < shipment.departure_date
            ):
                raise UserError(_("Expected Arrival Date cannot be before Departure Date."))
            if (
                shipment.arrival_date
                and shipment.departure_date
                and shipment.arrival_date < shipment.departure_date
            ):
                raise UserError(_("Arrival Date cannot be before Departure Date."))
            if (
                shipment.customs_clearance_date
                and shipment.arrival_date
                and shipment.customs_clearance_date < shipment.arrival_date
            ):
                raise UserError(_("Customs Clearance Date cannot be before Arrival Date."))
            if (
                shipment.permit_issue_date
                and shipment.permit_expiry_date
                and shipment.permit_expiry_date < shipment.permit_issue_date
            ):
                raise UserError(_("Permit Expiry Date cannot be before Permit Issue Date."))

    def _move_to_stage(self, expected_state, target_state):
        for shipment in self:
            if shipment.state != expected_state:
                raise UserError(
                    _(
                        "Shipment %(shipment)s cannot move from %(current)s to %(target)s.",
                        shipment=shipment.display_name,
                        current=dict(shipment._fields["state"].selection).get(
                            shipment.state, shipment.state
                        ),
                        target=dict(shipment._fields["state"].selection).get(
                            target_state, target_state
                        ),
                    )
                )
            shipment._validate_stage_transition(target_state)
            shipment.state = target_state
        return True

    def action_in_transit(self):
        return self._move_to_stage("draft", "in_transit")

    def action_customs(self):
        return self._move_to_stage("in_transit", "customs")

    def action_quarantine(self):
        return self._move_to_stage("customs", "quarantine")

    def action_release(self):
        return self._move_to_stage("quarantine", "released")

    def action_next_stage(self):
        actions = {
            "draft": "action_in_transit",
            "in_transit": "action_customs",
            "customs": "action_quarantine",
            "quarantine": "action_release",
        }
        for shipment in self:
            action = actions.get(shipment.state)
            if not action:
                raise UserError(
                    _(
                        "Shipment %s cannot advance from its current stage.",
                        shipment.display_name,
                    )
                )
            getattr(shipment, action)()
        return True

    def action_close_shipment(self):
        for shipment in self:
            if shipment.state != "released":
                raise UserError(_("Only a released shipment can be closed."))
            if not shipment.picking_id:
                shipment._auto_link_purchase_receipt()
            if not shipment.picking_id:
                raise UserError(_("Link a receipt before closing the shipment."))
            shipment._validate_stage_transition("released")

            picking = shipment.picking_id
            shipment.line_ids._check_medical_date_order()
            shipment._prepare_import_product_costing()
            validation_result = True
            try:
                if picking.state not in ("done", "cancel"):
                    picking.action_assign()
                    shipment._prepare_tracked_receipt_lines(picking)
                    active_moves = picking.move_ids.filtered(
                        lambda move: move.state not in ("done", "cancel")
                    )
                    # Odoo 19 stores the processed quantity in stock.move.quantity;
                    # older supported schemas call the same value quantity_done.
                    quantity_field = (
                        "quantity_done"
                        if "quantity_done" in active_moves._fields
                        else "quantity"
                    )
                    for move in active_moves:
                        move[quantity_field] = move.product_uom_qty
                        move.picked = True
                    validation_result = picking.with_context(
                        medical_import_shipment_close=True,
                        medical_import_shipment_ids=shipment.ids,
                        preserve_incoming_lot=True,
                        skip_immediate=True,
                        skip_backorder=True,
                    ).button_validate()
            except Exception as error:
                raise UserError(
                    _("Receipt %s could not be validated: %s", picking.display_name, error)
                ) from error

            if picking.state != "done" and isinstance(validation_result, dict):
                return validation_result

            if picking.state != "done":
                raise UserError(
                    _(
                        "Receipt %s was not validated. Complete any required "
                        "lot or serial details and try again.",
                        picking.display_name,
                    )
                )

            shipment._mark_closed_after_receipt()
        return True

    def _prepare_import_product_costing(self):
        """Use a landed-cost-compatible valuation method before receiving.

        Odoo cannot apply landed costs to products that use Standard Cost.
        Import shipments are received before their freight and customs charges
        are allocated, so Average Cost is the appropriate system default.  The
        change is deliberately made before validating the receipt so its stock
        valuation layer and the later landed-cost adjustment use one method.

        Odoo 19 allows products to have no category. Such products inherit the
        company cost method, which is Standard Cost by default. Assign those
        products to the canonical import category before validating the receipt.
        """
        for shipment in self:
            company = shipment.picking_id.company_id or self.env.company
            picking_products = shipment.picking_id.move_ids.filtered(
                lambda move: move.state != "cancel"
            ).product_id
            products = (picking_products | shipment.line_ids.product_id).filtered(
                "is_storable"
            ).with_company(company)
            if not products:
                continue

            import_category = self.env.ref(
                "medical_import_management.product_category_medical_import"
            ).with_company(company)
            changed_categories = self.env["product.category"]
            if import_category.property_cost_method != "average":
                import_category.write({"property_cost_method": "average"})
                changed_categories |= import_category

            uncategorized_products = products.filtered(lambda product: not product.categ_id)
            if uncategorized_products:
                uncategorized_products.product_tmpl_id.write(
                    {"categ_id": import_category.id}
                )

            categories = products.categ_id.with_company(company).filtered(
                lambda category: category.property_cost_method == "standard"
            )
            if categories:
                categories.write({"property_cost_method": "average"})
                changed_categories |= categories

            invalid_products = products.filtered(
                lambda product: product.cost_method not in ("average", "fifo")
            )
            if invalid_products:
                raise UserError(
                    _(
                        "These receipt products still do not support landed costs: "
                        "%(products)s. Set their effective costing method to Average "
                        "Cost or FIFO.",
                        products=", ".join(invalid_products.mapped("display_name")),
                    )
                )

            if uncategorized_products or changed_categories:
                details = []
                if uncategorized_products:
                    details.append(
                        _(
                            "assigned uncategorized products to %(category)s: %(products)s",
                            category=import_category.display_name,
                            products=", ".join(
                                uncategorized_products.mapped("display_name")
                            ),
                        )
                    )
                if changed_categories:
                    details.append(
                        _(
                            "set categories to Average Cost: %(categories)s",
                            categories=", ".join(
                                changed_categories.mapped("display_name")
                            ),
                        )
                    )
                shipment.message_post(
                    body=_(
                        "Prepared the receipt for landed-cost allocation: %(details)s.",
                        details="; ".join(details),
                    )
                )

    def _check_import_landed_cost_eligibility(self):
        """Give an actionable error before Odoo's generic landed-cost failure."""
        for shipment in self:
            picking = shipment.picking_id
            moves = picking.move_ids.filtered(
                lambda move: move.state != "cancel"
                and not move.product_uom.is_zero(move.quantity)
            )
            eligible_moves = moves.filtered(
                lambda move: move.product_id.is_storable
                and move.product_id.with_company(picking.company_id).cost_method
                in ("average", "fifo")
            )
            if eligible_moves:
                continue

            if not moves:
                raise UserError(
                    _(
                        "Receipt %(receipt)s has no completed, non-zero stock moves "
                        "to receive landed costs.",
                        receipt=picking.display_name,
                    )
                )
            raise UserError(
                _(
                    "No product on receipt %(receipt)s is eligible for landed costs. "
                    "The receipt products must be storable and use Average Cost or FIFO.",
                    receipt=picking.display_name,
                )
            )

    def _mark_closed_after_receipt(self):
        """Close shipments whose linked receipt was successfully posted."""
        for shipment in self.filtered(
            lambda record: record.state == "released"
            and record.picking_id.state == "done"
        ):
            shipment.state = "closed"
            shipment.message_post(
                body=_(
                    "Shipment closed and receipt %s was posted to Inventory.",
                    shipment.picking_id.display_name,
                )
            )

    def action_close(self):
        """Keep the base view/API entry point aligned with inventory validation."""
        return self.action_close_shipment()
