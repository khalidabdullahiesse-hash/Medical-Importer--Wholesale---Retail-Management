import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    expiry_quarantine_source_id = fields.Many2one(
        "stock.picking",
        string="Source Expiry Receipt",
        copy=False,
        index=True,
        readonly=True,
    )
    expiry_quarantine_picking_ids = fields.One2many(
        "stock.picking",
        "expiry_quarantine_source_id",
        string="Expiry Quarantine Transfers",
    )
    expiry_quarantine_count = fields.Integer(
        compute="_compute_expiry_quarantine_count"
    )

    nearest_expiration_date = fields.Datetime(
        string="Nearest Expiry",
        compute="_compute_expiry_indicator",
        help="The earliest expiry date among the batches on this transfer.",
    )
    expiry_days_remaining = fields.Integer(
        string="Days to Expiry",
        compute="_compute_expiry_indicator",
    )
    expiry_time_percent = fields.Integer(
        string="Expiry Time",
        compute="_compute_expiry_indicator",
        help="Visual expiry-time indicator. A full bar represents at least one year remaining.",
    )
    expiry_status = fields.Selection(
        selection=[
            ("no_data", "No expiry data"),
            ("expired", "Expired"),
            ("expiring_soon", "Expiring soon"),
            ("healthy", "Healthy stock"),
        ],
        string="Expiry Status",
        compute="_compute_expiry_indicator",
    )

    @api.depends("expiry_quarantine_picking_ids")
    def _compute_expiry_quarantine_count(self):
        for picking in self:
            picking.expiry_quarantine_count = len(
                picking.expiry_quarantine_picking_ids
            )

    def action_view_expiry_quarantine(self):
        self.ensure_one()
        transfers = self.expiry_quarantine_picking_ids
        action = {
            "type": "ir.actions.act_window",
            "name": _("Expiry Quarantine Transfers"),
            "res_model": "stock.picking",
            "view_mode": "list,form",
            "domain": [("id", "in", transfers.ids)],
            "context": {"create": False},
        }
        if len(transfers) == 1:
            action.update({"view_mode": "form", "res_id": transfers.id})
        return action

    @api.depends(
        "move_line_ids.expiration_date",
        "move_line_ids.lot_id.expiration_date",
    )
    def _compute_expiry_indicator(self):
        """Show the most urgent batch expiry represented by each transfer."""
        today = fields.Date.context_today(self)
        for picking in self:
            lines = picking.move_line_ids.filtered(
                lambda line: line.lot_id or line.expiration_date
            )
            expiration_dates = [
                line.lot_id.expiration_date or line.expiration_date
                for line in lines
                if line.lot_id.expiration_date or line.expiration_date
            ]
            nearest = min(expiration_dates) if expiration_dates else False
            picking.nearest_expiration_date = nearest
            picking.expiry_days_remaining = 0
            picking.expiry_time_percent = 0
            picking.expiry_status = "no_data"
            if not nearest:
                continue

            nearest_date = fields.Date.to_date(nearest)
            days_remaining = (nearest_date - today).days
            picking.expiry_days_remaining = days_remaining
            picking.expiry_time_percent = max(0, min(100, round(days_remaining / 365 * 100)))

            # Expiry and quality control are independent concerns.  A lot can
            # legitimately be in quality quarantine while its shelf life is
            # healthy, so quality_status must not override the date-based
            # indicator shown in the "Expiry Status" column.
            if days_remaining < 0:
                picking.expiry_status = "expired"
            elif days_remaining <= 30:
                picking.expiry_status = "expiring_soon"
            else:
                picking.expiry_status = "healthy"

    def button_validate(self):
        """Create receipt lots after Odoo has prepared the received quantities.

        Odoo creates move lines when a draft picking is validated. Preparing that
        state here ensures every tracked quantity has a line before automatic lot
        generation and before the standard lot/serial sanity check runs.
        """
        pickings = self.filtered(lambda picking: picking.state != "done")
        draft_pickings = pickings.filtered(lambda picking: picking.state == "draft")
        draft_pickings.action_confirm()
        pickings._check_incoming_expiration_times()
        for move in draft_pickings.move_ids:
            if move.product_uom.is_zero(
                move.quantity
            ) and not move.product_uom.is_zero(move.product_uom_qty):
                move.quantity = move.product_uom_qty

        pickings._create_automatic_receipt_lots()
        result = super().button_validate()
        pickings.filtered(lambda picking: picking.state == "done")._route_expiry_issues()
        return result

    def _route_expiry_issues(self):
        """Release healthy receipts and isolate short-dated/expired lots.

        Only direct receipts into the warehouse's main Stock location are
        handled here. Multi-step medical receipts already have their own
        review route and must continue through that approval workflow.
        """
        if self.env.context.get("medical_expiry_skip_quarantine"):
            return

        today = fields.Date.context_today(self)
        quarantine_deadline = fields.Date.add(today, days=30)
        for picking in self.filtered(lambda record: record.picking_type_code == "incoming"):
            warehouse = picking.picking_type_id.warehouse_id
            stock_location = warehouse.lot_stock_id
            quarantine_location = warehouse.wh_qc_stock_loc_id
            if (
                not warehouse
                or picking.location_dest_id != stock_location
                or not quarantine_location
                or quarantine_location == stock_location
            ):
                continue

            received_lines = picking.move_line_ids.filtered(
                lambda line: line.lot_id
                and line.product_uom_id.compare(line.quantity, 0) > 0
            )
            issue_lines = received_lines.filtered(
                lambda line: line.product_id.quarantine_required
                and line.lot_id.expiration_date
                and fields.Date.to_date(line.lot_id.expiration_date)
                <= quarantine_deadline
            )
            already_quarantined_lots = picking.expiry_quarantine_picking_ids.filtered(
                lambda transfer: transfer.state != "cancel"
            ).move_line_ids.lot_id
            issue_lines = issue_lines.filtered(
                lambda line: line.lot_id not in already_quarantined_lots
            )
            issue_lots = issue_lines.lot_id
            healthy_lots = (received_lines.lot_id - issue_lots).filtered(
                lambda lot: lot.quality_status not in ("rejected", "recalled")
            )
            if healthy_lots:
                healthy_lots.action_release()
            if not issue_lines:
                continue

            issue_lots.write(
                {
                    "quality_status": "quarantine",
                    "release_date": False,
                    "released_by_id": False,
                }
            )
            picking._move_expiry_issues_to_quarantine(
                issue_lines, stock_location, quarantine_location
            )

    def _move_expiry_issues_to_quarantine(
        self, issue_lines, stock_location, quarantine_location
    ):
        """Create an auditable internal transfer for only the affected lots."""
        self.ensure_one()
        # A lot may already be reserved for delivery by the time a migration or
        # scheduled re-check detects the issue. Remove those reservations first
        # so the affected stock cannot leave and can be physically quarantined.
        reserved_lines = self.env["stock.move.line"].search(
            [
                ("lot_id", "in", issue_lines.lot_id.ids),
                ("location_id", "=", stock_location.id),
                ("move_id.state", "not in", ("done", "cancel")),
            ]
        )
        reserved_moves = reserved_lines.move_id
        if reserved_moves:
            reserved_lines.filtered("picked").picked = False
            reserved_moves.filtered("picked").picked = False
            reserved_moves._do_unreserve()

        quant_model = self.env["stock.quant"]
        remaining_by_lot = {}
        transfer_items = []
        for line in issue_lines:
            key = (line.product_id.id, line.lot_id.id)
            available = remaining_by_lot.setdefault(
                key,
                quant_model._get_available_quantity(
                    line.product_id, stock_location, lot_id=line.lot_id
                ),
            )
            quantity = min(line.quantity, max(0, available))
            if line.product_uom_id.compare(quantity, 0) <= 0:
                continue
            transfer_items.append((line, quantity))
            remaining_by_lot[key] = available - quantity
        if not transfer_items:
            return

        warehouse = self.picking_type_id.warehouse_id
        quarantine_picking = self.env["stock.picking"].create(
            {
                "picking_type_id": warehouse.int_type_id.id,
                "location_id": stock_location.id,
                "location_dest_id": quarantine_location.id,
                "origin": _("Expiry quarantine: %(receipt)s", receipt=self.name),
                "expiry_quarantine_source_id": self.id,
            }
        )
        moves = self.env["stock.move"].create(
            [
                {
                    "picking_id": quarantine_picking.id,
                    "product_id": line.product_id.id,
                    "product_uom_qty": quantity,
                    "product_uom": line.product_uom_id.id,
                    "location_id": stock_location.id,
                    "location_dest_id": quarantine_location.id,
                }
                for line, quantity in transfer_items
            ]
        )
        quarantine_picking.action_confirm()
        quarantine_picking.action_assign()
        moves.move_line_ids.unlink()
        for move, (source_line, quantity) in zip(moves, transfer_items):
            self.env["stock.move.line"].create(
                {
                    "move_id": move.id,
                    "picking_id": quarantine_picking.id,
                    "product_id": source_line.product_id.id,
                    "product_uom_id": source_line.product_uom_id.id,
                    "location_id": stock_location.id,
                    "location_dest_id": quarantine_location.id,
                    "lot_id": source_line.lot_id.id,
                    "quantity": quantity,
                    "picked": True,
                }
            )
            move.picked = True
        quarantine_picking.with_context(
            skip_immediate=True,
            skip_backorder=True,
            skip_expired=True,
            medical_expiry_skip_quarantine=True,
        ).button_validate()

    def _check_incoming_expiration_times(self):
        """Block every receipt path until tracked products have a shelf life."""
        incoming_moves = self.filtered(
            lambda picking: picking.picking_type_code == "incoming"
            and picking.state not in ("done", "cancel")
        ).move_ids.filtered(
            lambda move: move.state not in ("done", "cancel")
            and (
                move.product_uom.compare(move.product_uom_qty, 0) > 0
                or move.product_uom.compare(move.quantity, 0) > 0
            )
        )
        invalid_products = incoming_moves.product_id.filtered(
            lambda product: product.tracking != "none"
            and product.use_expiration_date
            and product.expiration_time <= 0
        )
        if invalid_products:
            raise UserError(
                _(
                    "The following products have no Expiration Time configured: "
                    "%(products)s. Enter each medicine's shelf life in days before "
                    "receiving it.",
                    products=", ".join(invalid_products.mapped("display_name")),
                )
            )

    def _create_automatic_receipt_lots(self):
        preserve_preassigned = bool(
            self.env.context.get("preserve_incoming_lot")
            or self.env.context.get("import_file")
        )
        for picking in self.filtered(
            lambda record: record.picking_type_code == "incoming"
            and record.state not in ("done", "cancel")
        ):
            picking._split_automatic_serial_lines(preserve_preassigned)
            receipt_datetime = fields.Datetime.to_datetime(
                picking.date_done or fields.Datetime.now()
            )
            issued_date = fields.Date.context_today(picking, receipt_datetime)
            sequence = picking._automatic_lot_sequence()
            lines_and_dates = []
            lot_values = []

            lines = picking.move_line_ids.filtered(
                lambda line: line.product_id.tracking != "none"
                and line.product_uom_id.compare(line.quantity, 0) > 0
            )
            for line in lines:
                if line.lot_id.medical_auto_generated:
                    continue
                if preserve_preassigned and (line.lot_id or line.lot_name):
                    continue

                product = line.product_id
                expiration_datetime = False
                if product.use_expiration_date:
                    if product.expiration_time <= 0:
                        raise UserError(
                            _(
                                "Product %(product)s has no Expiration Time configured "
                                "- set it before receiving.",
                                product=product.display_name,
                            )
                        )
                    expiration_datetime = fields.Datetime.add(
                        receipt_datetime, days=product.expiration_time
                    )

                values = {
                    "name": picking._next_automatic_lot_name(
                        product, issued_date, sequence
                    ),
                    "product_id": product.id,
                    "company_id": picking.company_id.id,
                    "medical_auto_generated": True,
                    "manufacturing_date": issued_date,
                    "expiration_date": expiration_datetime,
                }
                if line.lot_name:
                    values["supplier_batch_number"] = line.lot_name
                lot_values.append(values)
                lines_and_dates.append((line, expiration_datetime))

            lots = (
                self.env["stock.lot"].create(lot_values)
                if lot_values
                else self.env["stock.lot"]
            )
            for lot, (line, expiration_datetime) in zip(lots, lines_and_dates):
                line.write(
                    {
                        "lot_id": lot.id,
                        "lot_name": False,
                        "manufacturing_date": issued_date,
                        "expiration_date": expiration_datetime,
                    }
                )

    def _split_automatic_serial_lines(self, preserve_preassigned):
        """Normalize imported serial quantities to one move line per unit."""
        self.ensure_one()
        serial_lines = self.move_line_ids.filtered(
            lambda line: line.product_id.tracking == "serial"
            and line.product_uom_id.compare(line.quantity, 0) > 0
            and not line.lot_id.medical_auto_generated
            and not (
                preserve_preassigned and (line.lot_id or line.lot_name)
            )
        )
        new_line_values = []
        for line in serial_lines:
            product_uom = line.product_id.uom_id
            unit_count = line.product_uom_id._compute_quantity(
                line.quantity, product_uom, round=False
            )
            rounded_count = round(unit_count)
            if product_uom.compare(unit_count, rounded_count) != 0:
                raise UserError(
                    _(
                        "Serial-tracked product %(product)s must be received in "
                        "whole units.",
                        product=line.product_id.display_name,
                    )
                )
            if rounded_count <= 1:
                continue

            unit_values = line.move_id._prepare_move_line_vals(quantity=1)
            line.write(
                {
                    "quantity": unit_values["quantity"],
                    "product_uom_id": unit_values["product_uom_id"],
                }
            )
            unit_values.update(
                {
                    "location_id": line.location_id.id,
                    "location_dest_id": line.location_dest_id.id,
                    "package_id": line.package_id.id or False,
                    "result_package_id": line.result_package_id.id or False,
                    "owner_id": line.owner_id.id or False,
                    "picked": line.picked,
                }
            )
            new_line_values.extend(
                dict(unit_values) for _index in range(rounded_count - 1)
            )
        if new_line_values:
            self.env["stock.move.line"].create(new_line_values)

    def _next_automatic_lot_name(self, product, issued_date, sequence=None):
        self.ensure_one()
        sequence = sequence or self._automatic_lot_sequence()
        sequence_value = sequence.with_context(
            ir_sequence_date=issued_date
        ).next_by_id()
        match = re.match(r"^(.*?)(\d+)(\D*)$", sequence_value)
        number, suffix = (
            (match.group(2), match.group(3))
            if match
            else (sequence_value, "")
        )
        product_code = re.sub(
            r"[^A-Za-z0-9._-]+", "-", product.default_code or str(product.id)
        ).strip("-")
        return "LOT/%s/%s/%s%s" % (
            product_code or product.id,
            issued_date.strftime("%Y%m%d"),
            number,
            suffix,
        )

    def _automatic_lot_sequence(self):
        """Return a company-owned sequence, cloning the XML template if needed."""
        self.ensure_one()
        Sequence = self.env["ir.sequence"].sudo().with_company(self.company_id)
        sequence = Sequence.search(
            [
                ("code", "=", "medical_expiry_management.auto_lot"),
                ("company_id", "=", self.company_id.id),
            ],
            limit=1,
        )
        if sequence:
            return sequence

        template = self.env.ref(
            "medical_expiry_management.seq_medical_auto_lot"
        ).sudo()
        return template.copy(
            {
                "name": _("Automatic Medical Lot - %s", self.company_id.name),
                "company_id": self.company_id.id,
            }
        )
