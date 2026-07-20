# Developer Handoff and Project Status Guide

Last verified: **19 July 2026**

This document is the starting point for any developer taking over the Medical
Importer, Wholesale & Retail Management System. It explains how to obtain the
complete source, run it, understand the modules, inspect the current database,
test changes, and identify the current development checkpoint.

## 1. Important handoff warning

The complete project is **not yet available from `origin/main`**.

At the time of this handoff:

- Remote repository: `https://github.com/khalidabdullahiesse-hash/Medical-Importer--Wholesale---Retail-Management-System.git`
- Remote `main`: commit `723eeff` (`adding the Project to github`)
- Current local branch: `codex/repository-portability`
- Current local commit: `dba523d` (`Repair repository portability and medical workflows`)
- The current branch does not have an upstream remote branch.
- `medical_sales_control/` and `medical_website/` are untracked.
- Docker, README, and two expiry test files have uncommitted changes.

Therefore, a developer who clones GitHub now will receive an older, incomplete
checkpoint. Before handing the project to another developer, the owner should
review, commit, and push all intended local changes. Do not use `git clean`,
`git reset --hard`, or checkout commands that discard files before the new
modules have been committed.

The owner can review the unpublished work with:

```powershell
git status --short --branch
git diff --stat
git diff
git log --oneline --decorate -10
```

## 2. Technology and runtime

- ERP framework: Odoo 19 Community
- Database: PostgreSQL 16
- Runtime: Docker Desktop and Docker Compose
- Odoo address: <http://127.0.0.1:8070>
- Development database: `medical_db`
- Odoo master password: `admin` (development only)
- PostgreSQL development user/password: `odoo` / `odoo`
- Main configuration: `config/odoo.conf`
- Container definition: `compose.yaml`
- Odoo image definition: `Dockerfile`

The credentials in this repository are for local development. Replace them and
use environment-managed secrets before any production deployment.

## 3. Project map

| Path | Purpose | Current status |
| --- | --- | --- |
| `medical_base/` | Shared medical products, partners, lots, compliance data, Kenyan defaults, and backend home pages | Implemented; installed in the live development DB |
| `medical_import_management/` | Purchase-to-import shipment workflow, payment-triggered shipment creation, import data, and receipt integration | Implemented; installed |
| `medical_import_routing/` | Recommended Vendor -> Input -> Medical Operation -> Stock receipt route | Implemented and tested in a disposable DB; not installed in the live `medical_db` |
| `medical_import_approval_gate/` | Simpler approval-before-receipt alternative to routing | Implemented and tested in a disposable DB; not installed in the live `medical_db` |
| `medical_expiry_management/` | FEFO allocation, expiry/quarantine controls, sale restrictions, scheduled notifications | Implemented; installed |
| `medical_sales_control/` | Customer approval, credit/discount/margin controls, order approvals, delivery controls, returns, and sales dashboard | Implemented and installed locally, but currently untracked in Git |
| `medical_website/` | Public Meducial website theme/templates | Implemented and installed locally, but currently untracked in Git |
| `third_party_addons/odoomates_accounting/` | Optional Odoo Mates Community accounting modules | Vendored third-party code; source and pinned revision are in its `SOURCE.md` |
| `config/` | Odoo runtime configuration | Development configuration present |
| `tools/` | Repository utility scripts | Inspect before use |
| `backups/` | Local database dumps; intentionally excluded from Git | Contains a pre-sales local backup |

## 4. Business workflow overview

The intended end-to-end route is:

1. Maintain medical product, manufacturer, regulatory, storage, and customer
   data in `medical_base`.
2. Create and confirm a purchase order.
3. Create the vendor bill and register payment.
4. `medical_import_management` creates the related import shipment.
5. Use exactly one receipt-control approach:
   - Recommended: `medical_import_routing` for Vendor -> Input -> Medical
     Operation -> Stock.
   - Alternative: `medical_import_approval_gate` for a simpler approval gate.
6. Record lots, expiry dates, quality status, quarantine/release information,
   cold-chain information, and import documents.
7. Release and close the shipment so accepted goods enter available stock.
8. `medical_expiry_management` allocates released stock using FEFO and blocks
   expired, quarantined, or otherwise invalid inventory.
9. `medical_sales_control` checks the customer and quotation for licence,
   credit, discount, margin, order-value, and short-expiry approvals.
10. Deliver approved stock, manage controlled returns into quarantine, and link
    stockable-product credit notes to approved received returns.

`medical_import_routing` and `medical_import_approval_gate` are mutually
exclusive. Never install both approaches in the same real database. Their
pre-install hooks are designed to block this configuration.

## 5. Get the complete source on another computer

First, the project owner must publish the current branch and untracked modules.
After that has happened, the receiving developer should run:

```powershell
git clone https://github.com/khalidabdullahiesse-hash/Medical-Importer--Wholesale---Retail-Management-System.git
cd Medical-Importer--Wholesale---Retail-Management-System
git fetch --all --prune
git branch -a
git log --oneline --decorate -10
git status --short --branch
```

Checkout the branch named by the owner. If the completed work is merged to
`main`, use:

```powershell
git switch main
git pull --ff-only
```

Confirm that all seven custom module directories listed in section 3 exist.
In particular, confirm that `medical_sales_control` and `medical_website` are
present. If they are missing, stop: the complete local work has not been pushed.

## 6. Start a clean development environment

Requirements:

- Git
- Docker Desktop with Docker Compose v2
- At least 4 GB RAM available to Docker
- Free disk space for the Odoo image, PostgreSQL volume, and filestore

Start the system:

```powershell
docker compose config
docker compose up --build -d
docker compose ps
docker compose logs -f odoo
```

Wait for Odoo to report that its HTTP service is running, then open
<http://127.0.0.1:8070>.

Useful daily commands:

```powershell
# View status
docker compose ps

# Follow Odoo logs
docker compose logs -f --tail=200 odoo

# Restart Odoo after Python changes
docker compose restart odoo

# Stop without deleting the database or filestore
docker compose down

# Start again using the existing data
docker compose up -d
```

Do not run `docker compose down -v` unless a fully clean environment is really
intended. The `-v` option deletes the Compose PostgreSQL and Odoo filestore
volumes and cannot be treated as a normal restart.

## 7. Create and install a fresh database

The checked-in configuration filters the runtime to `medical_db`. On a new
volume, open the database manager and create `medical_db`, or initialize it from
the command line.

For the recommended routed configuration, stop the long-running Odoo process
and install all custom modules in one controlled process:

```powershell
docker compose stop odoo
docker compose run --rm odoo odoo -d medical_db -i medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_website --without-demo=all --stop-after-init
docker compose up -d odoo
docker compose logs --tail=200 odoo
```

For the simpler approval-gate configuration, replace
`medical_import_routing` with `medical_import_approval_gate`.

Do not run a module install or upgrade through a second `odoo` process while
the main Odoo service remains active. Concurrent registry updates can cause
PostgreSQL serialization failures.

## 8. Upgrade modules after pulling code

For the recommended routed configuration:

```powershell
git pull --ff-only
docker compose up --build -d
docker compose stop odoo
docker compose run --rm odoo odoo -d medical_db -u medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_website --stop-after-init
docker compose up -d odoo
docker compose logs --tail=200 odoo
```

Before upgrading a shared or production-like database, create a database dump
and preserve the matching Odoo filestore.

## 9. Restore the current local database checkpoint

The local repository currently contains this ignored backup:

```text
backups/medical_db_before_sales_20260718.dump
```

It is a PostgreSQL dump created before the Sales Control work. It is not in Git
and must be transferred separately if another developer needs it. A PostgreSQL
dump alone may not contain Odoo attachments; transfer the corresponding
filestore as well when attachment continuity matters.

For most development, a fresh database plus module installation is safer and
more reproducible than relying on a private local dump.

## 10. Current verified development state

The local Docker services were running and healthy at the last verification.
The live `medical_db` had these custom modules installed:

- `medical_base` 19.0.1.0.1
- `medical_import_management` 19.0.1.0.0
- `medical_expiry_management` 19.0.1.0.0
- `medical_sales_control` 19.0.1.0.0
- `medical_website` 19.0.1.0.0

Neither receipt-control alternative was installed in `medical_db` at that
moment. Separate disposable databases showed successful installation of:

- the routed import stack;
- the approval-gate stack; and
- the routed stack together with Medical Sales Control.

All custom Python files passed a `py_compile` syntax check on 19 July 2026.
That syntax check does not replace Odoo installation tests or browser UAT.

Recent Odoo logs contained PostgreSQL `could not serialize access due to
concurrent update` errors involving `mail_presence`/websocket activity from 18
July. These are consistent with concurrent activity and should be monitored.
If they appear during upgrades, confirm that only one Odoo process is updating
the registry.

## 11. Run automated tests

Always use disposable database names for tests. The routing and approval-gate
stacks must be tested in different databases.

Recommended routed stack:

```powershell
docker compose stop odoo
docker compose run --rm odoo odoo -d medical_repo_routing_test -i medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control --test-enable --test-tags /medical_base,/medical_import_management,/medical_import_routing,/medical_expiry_management,/medical_sales_control --without-demo=all --stop-after-init
docker compose up -d odoo
```

Alternative approval-gate stack:

```powershell
docker compose stop odoo
docker compose run --rm odoo odoo -d medical_repo_gate_test -i medical_base,medical_import_management,medical_import_approval_gate,medical_expiry_management --test-enable --test-tags /medical_import_approval_gate --without-demo=all --stop-after-init
docker compose up -d odoo
```

Inspect the command exit code and search the complete output for failed tests,
tracebacks, and module load errors. Do not claim a passing test suite only
because the module reached the installed state.

Current custom automated test files:

- `medical_import_management/tests/`: 6 test files
- `medical_expiry_management/tests/`: 2 test files
- `medical_sales_control/tests/`: 1 test file

Manual workflow checks are documented in:

- `medical_import_management/TEST_PLAN.md`
- `medical_sales_control/README.md`

## 12. Manual UAT checklist

Use separate users for salesperson, customer approver, commercial approver,
warehouse, purchasing, and finance roles where possible.

### Purchasing and import

- Confirm a purchase order, create a vendor bill, and register payment.
- Confirm exactly one import shipment is created for the purchase order.
- Complete shipping, customs, quarantine, quality, and release information.
- Confirm an unreleased shipment cannot be closed.
- Confirm the selected receipt-control approach blocks premature receipt.
- Release/approve the medical operation and confirm stock moves correctly.
- Confirm lot, expiry, and quality information is preserved.

### Inventory and expiry

- Receive multiple lots with different expiry dates.
- Confirm FEFO proposes the earliest valid expiry first.
- Confirm expired, quarantined, rejected, recalled, or zero-stock lots cannot be
  sold or delivered.
- Confirm near-expiry warnings and scheduled notifications use the configured
  thresholds.
- Confirm an authorized override is logged and limited to the intended role.

### Controlled sales

- Confirm a draft, blocked, suspended, rejected, inactive, or expired-licence
  customer cannot confirm an order.
- Trigger discount, low-margin, high-value, over-credit, and short-expiry
  approvals.
- Confirm editing an approved commercial line expires its old approvals.
- Confirm credit exposure includes open invoices, overdue invoices, and
  uninvoiced orders.
- Validate delivery only from released, valid, FEFO-compliant lots.
- Approve and receive a return into quarantine.
- Confirm a stockable-product credit note requires the matching approved,
  received medical return.

### Website and permissions

- Open the public home page without being logged in.
- Check desktop and mobile layout, navigation, images, and calls to action.
- Verify that medical menus and records are only visible to the correct groups.
- Confirm no development credentials, internal documents, or restricted data
  are exposed publicly.

## 13. Development rules

- Extend native Odoo models and workflows instead of duplicating stock,
  purchase, sale, accounting, lot, or expiry truth.
- Keep manifests, model imports, access CSV files, security groups, views, data,
  and tests synchronized.
- Add upgrade-safe migrations when changing stored fields or business meaning.
- Use Odoo ORM and access controls; avoid direct SQL for normal business logic.
- Add automated tests for every blocking rule and approval transition.
- Never commit database dumps, filestores, logs, `.env` files, credentials, or
  locally downloaded installers.
- Keep third-party code isolated under `third_party_addons` and preserve its
  licence/source record.
- Back up the database and filestore before module upgrades in any important
  environment.

## 14. Known gaps and recommended next actions

The next developer should begin in this order:

1. Review and publish all intended local work, especially
   `medical_sales_control/` and `medical_website/`.
2. Add `medical_website` to the `Dockerfile` so the standalone built image
   contains it; the current local Compose bind mount makes it visible only when
   running from this source tree.
3. Update the root README install, upgrade, and test commands to include the
   website where appropriate.
4. Decide which import receipt-control approach is the production standard.
   The repository recommends routing, while the current live `medical_db` has
   neither alternative installed.
5. Run the full automated commands from section 11 on the exact code that will
   be pushed, saving complete logs and exit codes.
6. Complete the manual UAT checklist with business users and record evidence.
7. Review all security groups, record rules, approval permissions, and public
   website exposure.
8. Replace development credentials and design a production deployment,
   backup, restore, monitoring, mail, domain, TLS, and update process.
9. Add CI so every pushed branch installs and tests both supported module
   combinations in clean databases.

The project is at a strong local development/UAT checkpoint, not a confirmed
production-ready release. The code must first be fully committed and pushed,
then tested from a clean clone, followed by role-based functional acceptance
and production hardening.

## 15. Handoff evidence to send with the project

Send the receiving developer:

- the final Git branch name and commit hash;
- confirmation that the branch is pushed and visible remotely;
- `git status --short --branch` showing a clean tree;
- automated test logs and exit codes from clean disposable databases;
- the chosen receipt-control approach;
- database dump plus filestore only if current data is required;
- a list of configured users/roles without sending passwords in Git;
- UAT results and unresolved defects;
- production environment and backup ownership information.

With those items, another developer can reproduce the code, understand the
architecture, see the exact status, and continue without depending on the
original workstation.
