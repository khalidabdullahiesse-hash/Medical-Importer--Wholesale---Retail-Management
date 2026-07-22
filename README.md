# Medical Importer, Wholesale & Retail Management System

Odoo 19 Community deployment for medical importing, purchasing, inventory,
expiry/FEFO controls, routed medical approvals, sales, and accounting.

## Requirements

- Git
- Docker Desktop with Docker Compose
- At least 4 GB of free memory for Docker

No local Odoo or PostgreSQL installation is required.

## Start on a new device

```powershell
git clone https://github.com/khalidabdullahiesse-hash/Medical-Importer--Wholesale---Retail-Management-System.git
cd Medical-Importer--Wholesale---Retail-Management-System
docker compose up --build -d
docker compose logs -f odoo
```

Open <http://localhost:8070>. The Compose project creates persistent Docker
volumes for PostgreSQL and the Odoo filestore. The default development
credentials are in `compose.yaml` and `config/odoo.conf`; change them before a
production deployment.

On a new database, install the modules in this order (dependencies will also
install automatically):

1. Medical Import Management
2. Medical Import - Routed Medical Operations (recommended)
3. Medical Expiry Management
4. Medical Sales Control
5. Medical CRM
6. Odoo 19 Accounting Community (optional)

`medical_import_routing` and `medical_import_approval_gate` are alternative
receipt-control approaches. Do not install them together. The routed approach
provides the full Vendor -> Input -> Medical Operation -> Stock flow; the
approval gate is a simpler single-receipt alternative. Installation is blocked
if the other approach is already installed.

## Update an existing checkout

```powershell
git pull
docker compose up --build -d
docker compose run --rm odoo odoo -d medical_db -u medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm --stop-after-init
docker compose up -d odoo
```

Stop the main Odoo service before a module upgrade if it is actively serving
requests. Database backups, logs, `.env` files, and locally downloaded Odoo
installers are intentionally excluded from Git.

## Run repository tests

Use a disposable database name and restrict test tags to the custom modules:

```powershell
docker compose run --rm odoo odoo -d medical_repo_routing_test -i medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm --test-tags /medical_base,/medical_import_management,/medical_import_routing,/medical_expiry_management,/medical_sales_control,/medical_crm --stop-after-init
docker compose run --rm odoo odoo -d medical_repo_gate_test -i medical_base,medical_import_management,medical_import_approval_gate,medical_expiry_management --test-tags /medical_import_approval_gate --stop-after-init
```

The bundled Odoo Mates accounting add-ons are LGPL-3. Their upstream source and
pinned commit are recorded in
`third_party_addons/odoomates_accounting/SOURCE.md`.
"# Medical-Importer--Wholesale---Retail-Management" 
"# Medical-Importer--Wholesale---Retail-Management" 
