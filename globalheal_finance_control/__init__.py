from . import models
from . import wizard


def pre_init_hook(env):
    """Persist a safe Ethiopian company baseline before module data is loaded."""
    company = env.ref("base.main_company")
    ethiopia = env.ref("base.et")
    etb = env.ref("base.ETB")
    posted_moves = env["account.move"].sudo().search_count(
        [("company_id", "=", company.id), ("state", "=", "posted")]
    )
    if posted_moves and company.account_fiscal_country_id != ethiopia:
        from odoo.exceptions import UserError

        raise UserError(
            env._(
                "GlobalHeal Finance Control requires an Ethiopian accounting baseline. "
                "This company already has posted entries under another fiscal localization; "
                "migrate to a clean Ethiopian company/database instead of changing it in place."
            )
        )
    if not posted_moves:
        company.partner_id.country_id = ethiopia
        company.write(
            {
                "account_fiscal_country_id": ethiopia.id,
                "currency_id": etb.id,
            }
        )
        env.flush_all()


def post_init_hook(env):
    """Replace Odoo's queued generic chart with the Ethiopian chart."""

    def load_ethiopian_chart(callback_env):
        company = callback_env.ref("base.main_company")
        callback_env["account.chart.template"].try_loading(
            "et", company, install_demo=False, force_create=True
        )

    # During a new database install, Account queues generic_coa before this
    # module can set the company country. _register_hook executes this callback
    # after all modules are registered, which is the safe point to load a chart.
    env.registry._auto_install_template = load_ethiopian_chart
