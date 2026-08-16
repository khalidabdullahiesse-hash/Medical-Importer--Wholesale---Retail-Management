module = env["ir.module.module"].search(
    [("name", "=", "globalheal_finance_control")],
    limit=1,
)
env["ir.module.module"].update_list()
env.cr.commit()
module = env["ir.module.module"].search(
    [("name", "=", "globalheal_finance_control")],
    limit=1,
)
print(
    {
        "name": module.name,
        "state": module.state,
        "version": module.latest_version,
    }
)
