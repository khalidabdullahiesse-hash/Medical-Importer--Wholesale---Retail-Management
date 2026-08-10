<p align="center">\n  <img src=".github/assets/project-banner.svg" alt="Animated Medical Importer ERP project banner" width="100%" />\n</p>\n\n# Medical Importer, Wholesale & Retail Management

An Odoo 19 Community ERP for medical importers and distributors. It connects purchasing, shipment and customs tracking, controlled receiving, lot and expiry traceability, sales controls, CRM, and optional community accounting features in one Docker-based development environment.

## 🏥 Business problem

Medical supply chains need more control than a standard purchase-and-sale flow. Imported products must be linked to purchase orders, tracked through shipment stages, received with batch and expiry data, held for review, and released only after approval. Sales teams also need controls around customer eligibility, stock quality, expiry, returns, and auditability.

This repository implements those workflows as focused Odoo modules while retaining Odoo's standard purchase, inventory, accounting, CRM, and website models.

## ✨ Core capabilities

- Purchase-order-linked medical import shipments
- Shipment stages for in-transit, customs, quarantine, release, and closure
- Batch/lot creation with manufacturing and expiry dates during receiving
- Two alternative receipt-control approaches: routed quarantine or an approval gate
- Reviewer-controlled stock release and rejection reasons
- FEFO allocation, near-expiry monitoring, and expiry quarantine controls
- Customer approval, commercial approval, sales returns, and released-lot controls
- Medical CRM onboarding and scheduled follow-up workflows
- Optional public website module
- Docker Compose environment with PostgreSQL 16 and Odoo 19

## 🧩 Modules

| Module | Purpose |
|---|---|
| `medical_base` | Medical product, manufacturer, partner, lot, and import data foundation |
| `medical_import_management` | Links imports to purchase orders, receipts, shipment lines, batches, and expiry data |
| `medical_import_routing` | Routes receipts through Input and Medical Operation locations before Stock |
| `medical_import_approval_gate` | Applies a simpler approval gate to the standard incoming receipt |
| `medical_expiry_management` | Adds FEFO allocation, expiry monitoring, quarantine handling, and inventory reporting |
| `medical_sales_control` | Controls customer approval, sale approvals, released lots, returns, and related accounting actions |
| `medical_crm` | Adds pharmaceutical prospect and customer onboarding controls |
| `medical_website` | Provides a public Odoo website for the medical distributor |

> [!IMPORTANT]
> `medical_import_routing` and `medical_import_approval_gate` define alternative receipt-control approaches and must not be installed together. The modules include installation guards for this conflict.

## 🔄 Routed receiving workflow

The recommended routed approach uses Odoo's three-step receipt flow and creates the medical review after stock reaches the Medical Operation location.

```mermaid
flowchart TD
    A[Purchase order] --> B[Import shipment]
    B --> C[In transit and customs]
    C --> D[Vendor receipt to Input]
    D --> E[Transfer to Medical Operation]
    E --> F[Compliance review]
    F -->|Approved| G[Transfer to Stock]
    F -->|Rejected| H[Rejected lot status]
    G --> I[Controlled wholesale or retail sale]
```

The alternative approval-gate module keeps the normal warehouse route and blocks receipt validation until the linked medical operation is approved. See [MEDICAL_OPERATION_APPROACHES.md](MEDICAL_OPERATION_APPROACHES.md) for the implementation differences.

## ✅ Requirements

- Git
- Docker Desktop or Docker Engine with Docker Compose
- At least 4 GB of memory available to Docker

No local Odoo or PostgreSQL installation is required.

## 🐳 Docker quick start

```powershell
git clone https://github.com/khalidabdullahiesse-hash/Medical-Importer--Wholesale---Retail-Management.git
Set-Location Medical-Importer--Wholesale---Retail-Management
docker compose up --build -d
docker compose logs -f odoo
```

Open <http://localhost:8070>. PostgreSQL data and the Odoo filestore are stored in named Docker volumes.

The committed Compose and Odoo configuration use development credentials. Change all database and Odoo administrative credentials before any production deployment. Do not commit production passwords, database backups, customer exports, or environment files.

## 📦 Installation order

On a new Odoo database:

1. Install `medical_base`.
2. Install `medical_import_management`.
3. Install exactly one receipt-control module:
   - `medical_import_routing` for the full Vendor → Input → Medical Operation → Stock route; or
   - `medical_import_approval_gate` for approval on the standard incoming receipt.
4. Install `medical_expiry_management`.
5. Install `medical_sales_control`.
6. Install `medical_crm`.
7. Install `medical_website` if the public website is required.
8. Install the bundled Odoo Mates accounting application if its features are required.

Odoo resolves each module's declared dependencies automatically, but this order makes the intended architecture explicit.

## ♻️ Updating an existing checkout

```powershell
git pull
docker compose up --build -d
docker compose run --rm odoo odoo -d medical_db -u medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm --stop-after-init
docker compose up -d odoo
```

For an approval-gate installation, replace `medical_import_routing` with `medical_import_approval_gate`. Stop the main Odoo service before upgrading modules if it is actively serving requests, and back up the database and filestore first.

## 🧪 Tests

The repository contains Odoo transaction tests for the custom modules. Use disposable database names and select the custom-module test tags.

Routed approach:

```powershell
docker compose run --rm odoo odoo -d medical_repo_routing_test -i medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm --test-tags /medical_base,/medical_import_management,/medical_import_routing,/medical_expiry_management,/medical_sales_control,/medical_crm --stop-after-init
```

Approval-gate approach:

```powershell
docker compose run --rm odoo odoo -d medical_repo_gate_test -i medical_base,medical_import_management,medical_import_approval_gate,medical_expiry_management --test-tags /medical_import_approval_gate --stop-after-init
```

## 🎯 Engineering skills demonstrated

- Translating regulated business processes into Odoo models and workflows
- Extending purchase, stock, sales, CRM, accounting, website, and mail modules
- Designing role-based approval gates and traceable state transitions
- Implementing lot, expiry, FEFO, quarantine, and controlled-release rules
- Writing Odoo transaction tests for cross-module business behavior
- Packaging Odoo and PostgreSQL for repeatable Docker development

## ⚖️ Licensing and third-party software

The custom module manifests declare the LGPL-3 license. The bundled Odoo Mates accounting add-ons are third-party LGPL-3 software. Their upstream repository and pinned source commit are recorded in [third_party_addons/odoomates_accounting/SOURCE.md](third_party_addons/odoomates_accounting/SOURCE.md).

Odoo and PostgreSQL remain subject to their respective licenses. Review all applicable licenses before redistribution or production use.

## 👤 Author

Khalid Abdullahi Isse

[GitHub](https://github.com/khalidabdullahiesse-hash) · [LinkedIn](https://www.linkedin.com/in/khalid-abdullahi-isse-0461a3366)
