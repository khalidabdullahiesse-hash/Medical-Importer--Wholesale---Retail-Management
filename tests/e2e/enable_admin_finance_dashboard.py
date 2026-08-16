from odoo import Command


admin = env.ref("base.user_admin")
finance_group = env.ref(
    "globalheal_finance_control.group_globalheal_finance_user"
)
admin.write({"group_ids": [Command.link(finance_group.id)]})
env.registry.clear_cache()
env.cr.commit()

print(
    "Enabled GlobalHeal Finance Dashboard for "
    f"{admin.login} (user={admin.id}, group={finance_group.id})"
)
print(
    "Finance group active: "
    f"{admin.has_group('globalheal_finance_control.group_globalheal_finance_user')}"
)
menu = env.ref("globalheal_finance_control.menu_globalheal_finance_dashboard")
print(
    "Finance menu: "
    f"id={menu.id}, active={menu.active}, parent={menu.parent_id.complete_name}"
)
