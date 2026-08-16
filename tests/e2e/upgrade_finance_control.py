module = env["ir.module.module"].search(
    [("name", "=", "globalheal_finance_control")],
    limit=1,
)
module.button_immediate_upgrade()
env.cr.commit()

print(
    "Upgraded GlobalHeal Finance Control: "
    f"state={module.state}, version={module.latest_version}"
)
