from odoo import api, fields, models
from odoo.exceptions import ValidationError


class StockLot(models.Model):
    _inherit = "stock.lot"

    medical_auto_generated = fields.Boolean(
        string="Automatically Generated Medical Lot",
        default=False,
        copy=False,
        index=True,
        readonly=True,
    )

    @api.constrains("product_id", "expiration_date")
    def _check_medical_expiration_date(self):
        for lot in self:
            if lot.product_id.categ_id.is_medical_category and not lot.expiration_date:
                raise ValidationError(
                    self.env._(
                        "An expiration date is required for medical product "
                        "%(product)s, lot/serial %(lot)s.",
                        product=lot.product_id.display_name,
                        lot=lot.name,
                    )
                )

    @api.constrains("manufacturing_date", "expiration_date")
    def _check_medical_lot_date_order(self):
        for lot in self:
            if not lot.manufacturing_date or not lot.expiration_date:
                continue
            if lot.manufacturing_date > fields.Date.to_date(lot.expiration_date):
                raise ValidationError(
                    self.env._(
                        "The expiry date for medical product %(product)s, "
                        "batch %(lot)s must be after its manufacturing/issue date.",
                        product=lot.product_id.display_name,
                        lot=lot.name,
                    )
                )

    @api.model
    def _cron_create_near_expiry_activities(self):
        """Create one open activity per in-stock lot nearing expiration."""
        parameters = self.env["ir.config_parameter"].sudo()
        try:
            near_expiry_days = max(
                0,
                int(
                    parameters.get_param(
                        "medical_expiry_management.near_expiry_days", "30"
                    )
                ),
            )
        except (TypeError, ValueError):
            near_expiry_days = 30

        now = fields.Datetime.now()
        deadline = fields.Datetime.add(now, days=near_expiry_days)
        lots = self.search(
            [
                ("expiration_date", ">=", now),
                ("expiration_date", "<=", deadline),
                ("product_id.categ_id.is_medical_category", "=", True),
            ]
        )
        if not lots:
            return

        stocked_lot_ids = set(
            self.env["stock.quant"]
            .sudo()
            .search(
                [
                    ("lot_id", "in", lots.ids),
                    ("location_id.usage", "=", "internal"),
                    ("quantity", ">", 0),
                ]
            )
            .mapped("lot_id")
            .ids
        )
        lots = lots.filtered(lambda lot: lot.id in stocked_lot_ids)
        if not lots:
            return

        user = self._get_expiry_activity_user(parameters)
        activity_type = self.env.ref("mail.mail_activity_data_todo")
        product_model_id = self.env["ir.model"]._get_id("product.template")
        Activity = self.env["mail.activity"].sudo()
        for lot in lots:
            summary = self.env._("Near expiry: lot/serial %(lot)s", lot=lot.name)
            duplicate = Activity.search_count(
                [
                    ("res_model_id", "=", product_model_id),
                    ("res_id", "=", lot.product_id.product_tmpl_id.id),
                    ("activity_type_id", "=", activity_type.id),
                    ("summary", "=", summary),
                ],
                limit=1,
            )
            if duplicate:
                continue
            Activity.create(
                {
                    "activity_type_id": activity_type.id,
                    "res_model_id": product_model_id,
                    "res_id": lot.product_id.product_tmpl_id.id,
                    "user_id": user.id,
                    "summary": summary,
                    "note": self.env._(
                        "Lot/serial %(lot)s expires on %(date)s and has stock on hand.",
                        lot=lot.name,
                        date=fields.Datetime.to_string(lot.expiration_date),
                    ),
                    "date_deadline": fields.Date.context_today(self),
                }
            )

    @api.model
    def _get_expiry_activity_user(self, parameters):
        """Resolve alert owner from user ID, then group ID/XML ID, then admin."""
        user_value = parameters.get_param(
            "medical_expiry_management.expiry_alert_user_id"
        )
        if user_value and str(user_value).isdigit():
            user = self.env["res.users"].sudo().browse(int(user_value)).exists()
            if user and user.active:
                return user

        group_value = parameters.get_param(
            "medical_expiry_management.expiry_alert_group", "stock.group_stock_manager"
        )
        group = self.env["res.groups"]
        if group_value:
            if str(group_value).isdigit():
                group = group.sudo().browse(int(group_value)).exists()
            else:
                group = self.env.ref(group_value, raise_if_not_found=False)
        group_user = group.user_ids.filtered("active")[:1] if group else group
        return group_user or self.env.ref("base.user_admin")
