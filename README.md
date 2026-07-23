# Medical Importer, Wholesale & Retail Management System

Complete Odoo 19 Community development deployment for medical importing,
purchasing, inventory, expiry/FEFO controls, routed approvals, landed costs,
sales, CRM, accounting controls, and the customized website.

## What Git contains—and what it must not contain

Git contains the Docker definition, Odoo configuration, custom addon source,
third-party addon source, frontend assets, security rules, views, workflows,
and documentation. Odoo's standard Sales, Purchase, Inventory, Accounting,
Website, and other applications come from the `odoo:19.0` image.

Runtime state is intentionally separate:

- PostgreSQL stores installed-app state, records, settings, users/groups,
  access rules created through the UI, workflows, website pages, and most
  customization metadata.
- `/var/lib/odoo/filestore/<database>` stores attachments, uploaded documents,
  images, and binary website assets.
- The PostgreSQL dump and its matching filestore archive are required together
  to reproduce the complete system.

Never commit `.env`, database dumps, filestore archives, API keys, private keys,
or production documents. These are excluded by `.gitignore`.

## Source audit

Before handing off, run:

```bash
bash scripts/check-handoff.sh
```

The check fails when an addon or working-tree change is not in the current Git
commit. Review and commit every intended source change before another developer
clones or a server builds the project. Do not commit temporary Microsoft Office
`~$...docx` files.

For production, use `compose.prod.yaml`. It builds an immutable custom image,
does not bind-mount addon source, keeps PostgreSQL and Odoo state in named
volumes, and places Odoo behind Caddy with automatic HTTPS:

```bash
docker compose -f compose.prod.yaml up --build -d
```

Set `ODOO_DOMAIN` and `DEPLOY_SHA` in the server-only `.env` first. Development
continues to use `compose.yaml`.

## Requirements

- Git
- Docker Desktop (Windows/macOS) or Docker Engine (Linux)
- Docker Compose v2 (`docker compose`)
- Bash (Git Bash on Windows, or WSL with Docker Desktop integration enabled)
- At least 4 GB RAM available to Docker
- Enough free disk space for the database, filestore, images, and backups

No local Odoo or PostgreSQL installation is required.

## Clone and configure

```bash
git clone https://github.com/khalidabdullahiesse-hash/Medical-Importer--Wholesale---Retail-Management.git
cd Medical-Importer--Wholesale---Retail-Management
cp .env.example .env
```

Edit `.env` and replace both `change-me` values with different, long random
passwords. `POSTGRES_PASSWORD` protects PostgreSQL. `ODOO_ADMIN_PASSWD` is the
Odoo database-manager master password, not an Odoo user's login password.
At container startup, the master password and database credentials are written
only to a mode-`600` runtime configuration inside the container; they are not
stored in the tracked `config/odoo.conf`.

The defaults expose Odoo only on <http://127.0.0.1:8070>. Do not change
`ODOO_HTTP_BIND` to `0.0.0.0` on an untrusted network without a secured reverse
proxy, TLS, and firewall rules.

## Start and stop

```bash
bash scripts/start.sh
docker compose logs -f odoo
```

Open <http://127.0.0.1:8070>. Stop without deleting data:

```bash
bash scripts/stop.sh
```

`docker compose down` also preserves named volumes. **Do not run
`docker compose down -v`** unless you deliberately want to delete both the
database and filestore volumes.

## Create a matched database and filestore backup

Run this on the source computer:

```bash
bash scripts/backup.sh
```

The script briefly stops Odoo, leaves PostgreSQL running, creates a consistent
pair under `backups/<UTC timestamp>/`, writes SHA-256 checksums, and restarts
Odoo if it was previously running. The output directory is private by default
where the host filesystem supports Unix permissions.

The dump can contain business, personal, credential-hash, and configuration
data. Transfer the entire timestamped directory only through an encrypted,
access-controlled channel, such as:

- SFTP/SSH to the named developer account;
- an end-to-end encrypted file-sharing service with expiring access; or
- an archive encrypted to the developer's public key (for example, `age`).

Send the decryption key through a different secure channel when public-key
encryption is not used. Never upload the backup to a public GitHub release,
issue, commit, shared chat, or unprotected cloud link. Verify `SHA256SUMS` after
transfer:

```bash
cd path/to/transferred-backup
sha256sum -c SHA256SUMS
# On macOS without GNU coreutils:
shasum -a 256 -c SHA256SUMS
```

## Restore the complete system

The target developer first clones, creates `.env`, and starts the database:

```bash
cp .env.example .env
# Edit .env now.
docker compose up -d db
```

Then restore the matched files:

```bash
bash scripts/restore.sh \
  path/to/medical_db.dump \
  path/to/medical_db-filestore.tar.gz
```

The script validates both archives, asks the developer to type the target
database name, stops Odoo, replaces that database and filestore, and starts
Odoo. This is destructive for the target named in `ODOO_DB_NAME`. For an
intentional non-interactive restore:

```bash
RESTORE_CONFIRM=medical_db bash scripts/restore.sh \
  path/to/medical_db.dump \
  path/to/medical_db-filestore.tar.gz
```

The `.env` database name must match the source database/filestore name. A
database copied under a different name may contain attachment store paths that
do not match.

## Update the Apps list

After adding a module directory or pulling new source:

1. Sign in as an administrator.
2. Enable developer mode.
3. Open **Apps**.
4. Choose **Update Apps List**, then confirm.
5. Remove the default **Apps** filter if searching for a technical module.

Command-line installation of selected modules:

```bash
docker compose stop odoo
docker compose run --rm odoo odoo \
  -d medical_db \
  -i medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm,globalheal_finance_control,medical_website \
  --stop-after-init
docker compose up -d odoo
```

Upgrade installed custom modules after a source change:

```bash
docker compose stop odoo
docker compose run --rm odoo odoo \
  -d medical_db \
  -u medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_crm,globalheal_finance_control,medical_website \
  --stop-after-init
docker compose up -d odoo
```

Use the value of `ODOO_DB_NAME` if it differs from `medical_db`. Take a backup
before every upgrade. `medical_import_routing` and
`medical_import_approval_gate` are alternative receipt-control approaches; do
not install both. `globalheal_system_test` is test-only and must not be
installed in production.

## Addon and volume layout

- Custom addons: `/mnt/extra-addons`
- Bundled Odoo Mates addons: `/mnt/third-party-addons`
- Standard Odoo 19 addons: `/usr/lib/python3/dist-packages/odoo/addons`
- Odoo data/filestore named volume: `odoo-web-data`
- PostgreSQL named volume: `odoo-db-data`
- PostgreSQL container port: `5432`, not published to the host
- Odoo container port: `8069`, published to localhost port `8070` by default

The actual Docker volume names are prefixed by `COMPOSE_PROJECT_NAME`; keep that
value stable on a computer that already has data.

## Troubleshooting

### Missing module or menu

- Run `bash scripts/check-handoff.sh` on the source checkout and confirm the
  module is committed and pushed.
- Confirm the addon appears in `compose.yaml` and its parent path appears in
  `config/odoo.conf`.
- Rebuild/restart, update the Apps list, and upgrade the module.
- Inspect `docker compose logs odoo` for manifest, dependency, XML, access CSV,
  or Python import errors.
- Remember that menus can be hidden by the restored user's groups and company.

### Database connection or authentication errors

- Confirm `.env` exists and contains no surrounding quote mistakes.
- Run `docker compose config` and `docker compose ps`.
- Inspect `docker compose logs db` and wait for the health check to pass.
- A PostgreSQL password changed in `.env` does not modify the password already
  stored in an existing PostgreSQL volume. Restore into a fresh Compose project
  or deliberately update the database role password.

### Website styles or images are missing

- Confirm `medical_website` and its static files are committed.
- Confirm the database dump and filestore archive came from the same backup run.
- Upgrade `medical_website`, then clear the browser cache.
- Inspect Odoo logs for missing attachment files and asset compilation errors.

### Permission errors

- On Linux, make scripts executable with `chmod +x scripts/*.sh`, or invoke them
  with `bash scripts/<name>.sh`.
- On Windows, run the scripts from **Git Bash**. If using WSL instead, first
  enable Docker Desktop integration for that WSL distribution.
- Do not run Odoo as root. The image and named volume use the `odoo` user.
- If bind-mounted addon reads fail, ensure directories/files are readable by the
  Docker VM/container.

### Docker volume confusion

```bash
docker compose config --volumes
docker volume ls
docker compose ps -a
```

Changing the checkout directory or `COMPOSE_PROJECT_NAME` can make Compose use
different volumes, which looks like an empty system. Set the original project
name or restore the matched backup pair. Never manually copy a live PostgreSQL
data directory between PostgreSQL versions; use `pg_dump`/`pg_restore`.

### Restore errors

- Check available disk space.
- Verify `sha256sum -c SHA256SUMS`.
- Confirm the dump is PostgreSQL custom format (`pg_restore --list file.dump`).
- Confirm the filestore archive has one top-level directory equal to
  `ODOO_DB_NAME`.
- Read `docker compose logs db odoo`.

## Why the restored developer sees the same system

Once all intended source is committed/pushed and the developer restores the
matched database plus filestore, they receive:

- the same custom Python business rules and workflows from Git;
- the same XML views, menus, groups, ACLs, record rules, JS, CSS/SCSS, HTML/QWeb,
  and website module files from Git;
- the same installed standard/custom applications, records, settings,
  companies, users/groups, and database-resident website customizations from
  PostgreSQL; and
- the same uploaded images, documents, attachments, and generated binary assets
  from the Odoo filestore.

The match is conditional on using the same Git commit, compatible Docker image
versions, and the database/filestore pair from one backup run. Git alone cannot
reproduce database records or attachments.

Additional operating documentation:

- [`FULL_SYSTEM_WORKFLOW.md`](FULL_SYSTEM_WORKFLOW.md)
- [`DEVELOPER_HANDOFF.md`](DEVELOPER_HANDOFF.md)
- [`GlobalHeal_Full_System_Workflow_SOP.docx`](GlobalHeal_Full_System_Workflow_SOP.docx)
