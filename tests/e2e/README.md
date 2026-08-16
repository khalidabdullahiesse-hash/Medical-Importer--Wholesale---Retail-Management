# Medical accounting dashboard E2E

The suite expects the disposable QA database seeded by `seed_dashboard.py`.

```powershell
cd tests/e2e
npm install
npm test
```

Environment overrides:

- `ODOO_BASE_URL` (default `http://127.0.0.1:8091`)
- `ODOO_DASHBOARD_ACTION_ID` (default `549`)
- `ODOO_ADMIN_LOGIN` / `ODOO_ADMIN_PASSWORD`
- `ODOO_SALES_LOGIN` / `ODOO_SALES_PASSWORD`
- `PLAYWRIGHT_CHROMIUM_EXECUTABLE` when using a system Chromium/Edge binary
