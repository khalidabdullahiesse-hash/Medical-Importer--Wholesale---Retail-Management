from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def _default_medical_price_markup_percentage(self):
        return self.env.company.medical_default_cost_markup_percentage

    medical_minimum_margin = fields.Float(
        string="Minimum Sales Margin (%)",
        help="Leave at zero to use the company minimum sales margin.",
        tracking=True,
    )
    medical_price_markup_percentage = fields.Float(
        string="Cost Markup (%)",
        default=_default_medical_price_markup_percentage,
        tracking=True,
        help="Percentage added to the current landed cost to calculate the suggested sales price.",
    )
    medical_suggested_sales_price = fields.Monetary(
        string="Suggested Sales Price",
        compute="_compute_medical_suggested_price",
        currency_field="currency_id",
    )
    medical_suggested_margin = fields.Float(
        string="Suggested Margin (%)",
        compute="_compute_medical_suggested_price",
    )
    medical_pricing_state = fields.Selection(
        [
            ("draft", "Draft"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("expired", "Expired"),
        ],
        string="Pricing Status",
        default="draft",
        required=True,
        index=True,
        tracking=True,
        copy=False,
    )
    medical_cost_effective_date = fields.Date(
        string="Cost Effective Date",
        tracking=True,
    )
    medical_cost_source = fields.Char(
        string="Landed Cost Source",
        tracking=True,
        help="Approved receipt, import shipment, or landed-cost reference.",
    )
    medical_price_review_date = fields.Date(
        string="Price Review Date",
        tracking=True,
    )
    medical_price_approved_by_id = fields.Many2one(
        "res.users",
        string="Price Approved By",
        readonly=True,
        copy=False,
    )
    medical_price_approved_date = fields.Datetime(
        string="Price Approved On",
        readonly=True,
        copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        default_markup = self.env.company.medical_default_cost_markup_percentage
        today = fields.Date.context_today(self)
        for vals in vals_list:
            vals.setdefault("medical_price_markup_percentage", default_markup)
            if vals.get("standard_price", 0.0) > 0.0:
                vals.setdefault("medical_cost_effective_date", today)
                vals.setdefault("medical_cost_source", self.env._("Automatic Odoo product cost"))
        return super().create(vals_list)

    @api.constrains("medical_minimum_margin")
    def _check_medical_minimum_margin(self):
        for product in self:
            if not 0.0 <= product.medical_minimum_margin < 100.0:
                raise ValidationError(self.env._("Minimum sales margin must be between 0 and 100%."))

    @api.constrains("medical_price_markup_percentage")
    def _check_medical_price_markup_percentage(self):
        for product in self:
            if product.medical_price_markup_percentage < 0.0:
                raise ValidationError(self.env._("Cost markup cannot be negative."))

    @api.depends("standard_price", "medical_price_markup_percentage")
    def _compute_medical_suggested_price(self):
        for product in self:
            suggested_price = product.standard_price * (
                1.0 + product.medical_price_markup_percentage / 100.0
            )
            product.medical_suggested_sales_price = suggested_price
            product.medical_suggested_margin = (
                (suggested_price - product.standard_price) / suggested_price * 100.0
                if suggested_price
                else 0.0
            )

    def action_apply_medical_price_markup(self):
        for product in self:
            if product.standard_price <= 0:
                raise ValidationError(
                    self.env._("Enter a positive landed cost before applying the markup.")
                )
            if product.medical_price_markup_percentage <= 0:
                raise ValidationError(
                    self.env._("Enter a positive cost markup percentage first.")
                )
            product.list_price = product.medical_suggested_sales_price
        return True

    def _ensure_medical_pricing_approver(self):
        if not self.env.user.has_group(
            "medical_sales_control.group_medical_sales_commercial_approver"
        ):
            raise AccessError(self.env._("Only a commercial approver can approve product pricing."))

    def action_submit_medical_pricing(self):
        for product in self:
            if product.standard_price <= 0:
                raise ValidationError(self.env._("Enter an approved landed cost before submitting pricing."))
            if product.list_price <= 0:
                raise ValidationError(self.env._("Enter a positive sales price before submitting pricing."))
        self.write({"medical_pricing_state": "pending"})
        return True

    def action_approve_medical_pricing(self):
        self._ensure_medical_pricing_approver()
        for product in self:
            if product.medical_pricing_state != "pending":
                raise ValidationError(self.env._("Only pending product pricing can be approved."))
        self.write(
            {
                "medical_pricing_state": "approved",
                "medical_price_approved_by_id": self.env.user.id,
                "medical_price_approved_date": fields.Datetime.now(),
            }
        )
        return True

    def action_expire_medical_pricing(self):
        self._ensure_medical_pricing_approver()
        self.write({"medical_pricing_state": "expired"})
        return True

    def write(self, vals):
        if vals.get("standard_price", 0.0) > 0.0:
            vals = dict(vals)
            vals.setdefault("medical_cost_effective_date", fields.Date.context_today(self))
            vals.setdefault(
                "medical_cost_source",
                self.env.context.get("medical_cost_source")
                or self.env._("Automatic Odoo product cost update"),
            )
        pricing_sensitive = {
            "standard_price",
            "list_price",
            "max_retail_price",
            "medical_minimum_margin",
            "medical_price_markup_percentage",
            "medical_cost_effective_date",
            "medical_cost_source",
        }
        if pricing_sensitive.intersection(vals) and not self.env.context.get(
            "skip_medical_price_expiry"
        ):
            approved = self.filtered(lambda product: product.medical_pricing_state == "approved")
            if approved:
                approved.with_context(skip_medical_price_expiry=True).write(
                    {"medical_pricing_state": "expired"}
                )
        return super().write(vals)


class ProductProduct(models.Model):
    _inherit = "product.product"

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        products_with_cost = products.filtered(lambda product: product.standard_price > 0.0)
        if products_with_cost:
            products_with_cost.product_tmpl_id.with_context(
                skip_medical_price_expiry=True
            ).write(
                {
                    "medical_cost_effective_date": fields.Date.context_today(self),
                    "medical_cost_source": self.env._("Automatic Odoo product cost"),
                }
            )
        return products

    def action_submit_medical_pricing(self):
        return self.product_tmpl_id.action_submit_medical_pricing()

    def action_approve_medical_pricing(self):
        return self.product_tmpl_id.action_approve_medical_pricing()

    def action_expire_medical_pricing(self):
        return self.product_tmpl_id.action_expire_medical_pricing()

    def action_apply_medical_price_markup(self):
        return self.product_tmpl_id.action_apply_medical_price_markup()

    def write(self, vals):
        approved_templates = self.product_tmpl_id.filtered(
            lambda template: template.medical_pricing_state == "approved"
        )
        result = super().write(vals)
        if vals.get("standard_price", 0.0) > 0.0:
            self.product_tmpl_id.with_context(skip_medical_price_expiry=True).write(
                {
                    "medical_cost_effective_date": fields.Date.context_today(self),
                    "medical_cost_source": self.env.context.get("medical_cost_source")
                    or self.env._("Automatic Odoo product cost update"),
                }
            )
        if (
            "standard_price" in vals
            and approved_templates
            and not self.env.context.get("skip_medical_price_expiry")
        ):
            approved_templates.with_context(skip_medical_price_expiry=True).write(
                {"medical_pricing_state": "expired"}
            )
        return result
