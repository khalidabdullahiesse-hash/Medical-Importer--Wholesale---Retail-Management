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

    @api.model
    def _line_commands_for_purchase(self, purchase):
        """Build shipment products directly from the selected purchase order."""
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
            if not line.display_type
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
                values.setdefault("purchase_order_id", purchase_id)
                values.setdefault("purchase_id", purchase_id)
                if "line_ids" not in values:
                    purchase = self.env["purchase.order"].browse(purchase_id)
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
            vals = dict(
                vals,
                line_ids=[Command.clear(), *self._line_commands_for_purchase(purchase)],
            )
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
                shipment.purchase_order_id = shipment.purchase_id
                shipment.purchase_order_ids = [Command.set(shipment.purchase_id.ids)]
                shipment.picking_id = self._receipt_for_purchase(shipment.purchase_id)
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

    def action_next_stage(self):
        next_stage = {
            "draft": "in_transit",
            "in_transit": "customs",
            "customs": "quarantine",
            "quarantine": "released",
        }
        for shipment in self:
            if shipment.state in next_stage:
                shipment.state = next_stage[shipment.state]
            else:
                raise UserError(
                    _(
                        "Shipment %s cannot advance from its current stage.",
                        shipment.display_name,
                    )
                )
        return True

    def action_close_shipment(self):
        for shipment in self:
            if shipment.state != "released":
                raise UserError(_("Only a released shipment can be closed."))
            if not shipment.picking_id:
                shipment._auto_link_purchase_receipt()
            if not shipment.picking_id:
                raise UserError(_("Link a receipt before closing the shipment."))

            picking = shipment.picking_id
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
