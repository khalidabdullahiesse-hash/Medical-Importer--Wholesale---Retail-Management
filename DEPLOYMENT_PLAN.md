# Production Deployment Plan — Odoo 19 Medical Management System

Date prepared: 2026-07-23

## 1. Objective

Deploy the complete localhost system to production, including:

- Odoo 19 Community;
- every approved custom and third-party addon;
- the exact PostgreSQL database state;
- the matching Odoo filestore;
- installed-module state, settings, users, groups, website content, attachments,
  and other database-resident customizations;
- secure production configuration, persistent storage, TLS, backups, monitoring,
  verification, and rollback.

The deployment is complete only when the server runs the same reviewed Git
commit and restored database/filestore pair that were captured from localhost.

## 2. Confirmed reason the current deployment is incomplete

The current local working tree does **not** match `origin/main`. `HEAD` and
`origin/main` point to the same commit, but localhost has many modified and
untracked files that have never been committed or pushed.

Important untracked custom addons include:

- `globalheal_finance_control`
- `medical_landed_cost_automation`
- `globalheal_system_test` (test-only; do not install in production)

There are also uncommitted changes to the Dockerfile, Compose configuration,
Odoo configuration, custom addon code, deployment entrypoint, migrations, and
backup/restore scripts. A server that clones `origin/main` cannot receive these
files. It therefore builds an older image and appears to deploy only Odoo or an
older subset of the custom project.

There are four separate layers that must be deployed:

| Layer | Contains | Deployment method |
|---|---|---|
| Odoo runtime | Standard Odoo 19 code | Pinned Docker base image |
| Project source | Python, XML, JS, CSS, manifests, custom addons | Reviewed Git commit baked into a custom image |
| PostgreSQL | Installed apps, settings, users, records, UI/website metadata | Consistent database dump and restore |
| Filestore | Attachments, images, documents, generated binary assets | Archive paired with the database dump |

Deploying only the first or first two layers will not reproduce localhost.

## 3. Target production architecture

Use an Ubuntu LTS server with Docker Engine and Docker Compose v2:

```text
Internet
   |
HTTPS :443
   |
Reverse proxy (Caddy or Nginx, TLS certificate)
   |
Odoo custom image :8069 (private Docker network)
   |
PostgreSQL 16 (private Docker network, no public port)

Persistent volumes:
  PostgreSQL data -> encrypted server disk
  /var/lib/odoo  -> encrypted server disk

Off-server encrypted backups:
  PostgreSQL dump + matching filestore archive + checksums
```

Production should run an immutable custom image. Do not depend on localhost
bind mounts for production. The image itself must contain the approved addons.
Bind mounts such as `./medical_base:/mnt/extra-addons/...` are convenient for
development, but they can hide the files baked into an image when a server
checkout is absent, stale, or mounted from the wrong directory.

## 4. Phase A — freeze and audit localhost

1. Announce a short content freeze. Do not let users change records or upload
   files between the final database and filestore capture.
2. Create a deployment branch:

   ```bash
   git switch -c codex/production-deployment
   ```

3. Review every modified and untracked file:

   ```bash
   git status --short
   git diff --stat
   git diff
   ```

4. Remove temporary artifacts from deployment scope. In particular, do not
   commit Office lock files, `.env`, database dumps, filestore archives,
   credentials, keys, logs, caches, or test output.
5. Decide which alternative import-control module production uses:
   `medical_import_routing` or `medical_import_approval_gate`. Do not install
   both unless their coexistence has been explicitly tested.
6. Keep `globalheal_system_test` in source only if it is useful for staging, but
   never install it in production.
7. Add a `.dockerignore` before building. It should exclude at least:

   ```text
   .git
   .env
   .env.*
   !.env.example
   backups
   filestore
   *.dump
   *.dump.gz
   *.sql
   *.sql.gz
   .codex-backups
   .codex-review
   .tmp_*
   __pycache__
   *.pyc
   ~$*
   ```

   This prevents secrets, private backups, and the current multi-gigabyte
   workspace from being sent into the Docker build context.
8. Run source checks:

   ```bash
   bash scripts/check-handoff.sh
   python -m compileall \
     medical_base medical_import_management medical_import_routing \
     medical_import_approval_gate medical_expiry_management \
     medical_sales_control medical_landed_cost_automation medical_crm \
     globalheal_finance_control medical_website
   ```

9. Review, stage, and commit only the intended production files. Push the
   deployment branch and open a pull request. After review, merge it to the
   branch used by the server.
10. On a separate clean directory, prove that the pushed commit is sufficient:

    ```bash
    git clone <repository-url> clean-deployment-test
    cd clean-deployment-test
    git checkout <deployment-commit-sha>
    bash scripts/check-handoff.sh
    ```

**Gate A:** `git status --short` is empty, every production addon is returned by
`git ls-files`, and a clean clone builds without using any file from the
original localhost directory.

## 5. Phase B — make the image production-safe

Create a production Compose override or `compose.prod.yaml` with these rules:

- use the custom image built from this repository, not `image: odoo:19.0`;
- remove every source-code bind mount;
- retain only the PostgreSQL and `/var/lib/odoo` persistent volumes;
- pin the application image with the Git SHA, for example
  `registry.example.com/globalheal-odoo:<git-sha>`;
- use Docker secrets or a server-only `.env` with mode `600`;
- never publish PostgreSQL port 5432;
- bind Odoo to localhost or expose it only to the reverse proxy network;
- enable `proxy_mode = True` only behind a correctly configured trusted reverse
  proxy;
- add an HTTP health check;
- set appropriate workers, memory limits, and timeouts after load testing;
- keep `COMPOSE_PROJECT_NAME` stable so Compose continues to use the intended
  named volumes.

The Dockerfile must copy all production addons:

```text
/mnt/extra-addons/medical_base
/mnt/extra-addons/medical_import_management
/mnt/extra-addons/medical_import_routing OR medical_import_approval_gate
/mnt/extra-addons/medical_expiry_management
/mnt/extra-addons/medical_sales_control
/mnt/extra-addons/medical_landed_cost_automation
/mnt/extra-addons/medical_crm
/mnt/extra-addons/globalheal_finance_control
/mnt/extra-addons/medical_website
/mnt/third-party-addons/*
```

`addons_path` must contain all three parent locations:

```ini
addons_path = /usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons,/mnt/third-party-addons
```

Build with a traceable tag:

```bash
export DEPLOY_SHA="$(git rev-parse HEAD)"
docker build --pull \
  --label org.opencontainers.image.revision="$DEPLOY_SHA" \
  -t "globalheal-odoo:$DEPLOY_SHA" .
```

Verify the image before publishing:

```bash
docker run --rm --entrypoint sh "globalheal-odoo:$DEPLOY_SHA" -c \
  'test -f /mnt/extra-addons/medical_base/__manifest__.py &&
   test -f /mnt/extra-addons/medical_sales_control/__manifest__.py &&
   test -f /mnt/extra-addons/medical_landed_cost_automation/__manifest__.py &&
   test -f /mnt/extra-addons/globalheal_finance_control/__manifest__.py &&
   test -f /mnt/extra-addons/medical_website/__manifest__.py'
```

Push this exact immutable tag to the selected private registry. The server must
pull this tag; it must not silently fall back to the stock Odoo image or the
floating `latest` tag.

**Gate B:** a container created from the registry image, with no source mounts,
contains every approved addon and starts with the correct `addons_path`.

## 6. Phase C — staging rehearsal

Before changing production:

1. Provision an isolated staging database and filestore volumes.
2. Capture localhost using the existing matched-pair backup procedure:

   ```bash
   bash scripts/backup.sh
   cd backups/<UTC-timestamp>
   sha256sum -c SHA256SUMS
   ```

3. Transfer the complete timestamped backup directory through encrypted SFTP or
   another access-controlled encrypted channel. Never put it in Git or a public
   download.
4. Restore the matching database dump and filestore archive into staging:

   ```bash
   RESTORE_CONFIRM=medical_db bash scripts/restore.sh \
     /secure/path/medical_db.dump \
     /secure/path/medical_db-filestore.tar.gz
   ```

5. Start staging with the exact proposed production image tag.
6. Confirm custom addons exist inside the running container:

   ```bash
   docker compose exec odoo sh -c \
     'find /mnt/extra-addons -mindepth 2 -maxdepth 2 -name __manifest__.py -print | sort'
   ```

7. Upgrade the modules already installed in the restored database. Use the
   selected routing/approval module and exclude `globalheal_system_test`:

   ```bash
   docker compose stop odoo
   docker compose run --rm odoo odoo \
     -d "$ODOO_DB_NAME" \
     -u medical_base,medical_import_management,medical_import_routing,medical_expiry_management,medical_sales_control,medical_landed_cost_automation,medical_crm,globalheal_finance_control,medical_website \
     --stop-after-init
   docker compose up -d odoo
   ```

   If an approved custom module was not installed on localhost, install it with
   `-i` only after validating its dependencies and migrations. Do not use
   `-i` indiscriminately on production.
8. Review the entire upgrade log. Any Python traceback, missing dependency,
   failed migration, XML parse error, missing external ID, ACL error, or asset
   compilation error blocks production.
9. Run user acceptance tests for:

   - login, companies, users, and access groups;
   - purchasing and medical import workflow;
   - the selected receipt approval/routing workflow;
   - inventory receipts, lots, expiry, and FEFO;
   - landed cost calculation and posting;
   - sales pricing, approvals, credit controls, returns, and invoices;
   - CRM workflow;
   - finance controls and accounting reports;
   - website pages, menus, forms, images, styles, and attachments;
   - email, scheduled actions, reports, and PDF generation.

**Gate C:** the restored staging system matches localhost, all upgrade commands
exit successfully, and business owners approve the workflow checks.

## 7. Phase D — server preparation

1. Provision the server with:

   - supported Ubuntu LTS;
   - current Docker Engine and Compose v2;
   - minimum 4 GB RAM, with sizing increased for real users and workers;
   - sufficient encrypted disk for database, filestore, images, build cache,
     logs, and at least two local backup generations;
   - firewall allowing only SSH and HTTPS;
   - SSH keys, disabled password login where practical, and a non-root deploy
     account;
   - automatic security updates and time synchronization.

2. Configure DNS and a reverse proxy with TLS.
3. Create a protected application directory and server-only secrets file:

   ```bash
   install -d -m 750 /opt/globalheal-odoo
   install -m 600 /dev/null /opt/globalheal-odoo/.env
   ```

4. Generate independent, long random values for PostgreSQL and Odoo master
   passwords. Do not reuse localhost defaults.
5. Configure off-server encrypted backups and a restore-test schedule.
6. Record the expected:

   - Git commit SHA;
   - image digest and image tag;
   - Odoo version;
   - PostgreSQL major version;
   - database name;
   - Compose project name;
   - backup timestamp and SHA-256 checksums.

## 8. Phase E — production migration

1. Take a verified backup of the existing server before changing it.
2. Put localhost/source production in maintenance mode and stop writes.
3. Create one final matched database/filestore backup.
4. Verify checksums locally and again after encrypted transfer.
5. Pull the exact reviewed image tag on the server.
6. Start PostgreSQL only.
7. Restore the final matched database and filestore pair.
8. Run module upgrades while the public Odoo service remains stopped.
9. Start Odoo, then the reverse proxy.
10. Do not expose the service to users until the verification gate passes.

Suggested server sequence, adjusted to the final production Compose filename:

```bash
cd /opt/globalheal-odoo
docker compose -f compose.prod.yaml pull
docker compose -f compose.prod.yaml up -d db
RESTORE_CONFIRM=medical_db bash scripts/restore.sh \
  /secure/path/medical_db.dump \
  /secure/path/medical_db-filestore.tar.gz
docker compose -f compose.prod.yaml stop odoo
docker compose -f compose.prod.yaml run --rm odoo odoo \
  -d medical_db \
  -u <approved-comma-separated-production-module-list> \
  --stop-after-init
docker compose -f compose.prod.yaml up -d
```

## 9. Production verification gate

Run and save the output of:

```bash
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs --tail=300 odoo
docker compose -f compose.prod.yaml exec odoo odoo --version
docker compose -f compose.prod.yaml exec odoo sh -c \
  'grep "^addons_path" /tmp/odoo-runtime.conf || true'
docker compose -f compose.prod.yaml exec odoo sh -c \
  'find /mnt/extra-addons -mindepth 2 -maxdepth 2 -name __manifest__.py -print | sort'
```

Inside Odoo:

1. Enable developer mode.
2. Update the Apps list.
3. Remove the default Apps filter when searching for technical modules.
4. Confirm every approved production custom module is installed at the expected
   version.
5. Confirm `globalheal_system_test` is not installed.
6. Repeat the staging business acceptance checklist.
7. Test one attachment/image from the restored filestore.
8. Confirm scheduled jobs, outgoing email, reports, website assets, and PDF
   generation.
9. Confirm HTTPS, redirects, secure cookies, proxy headers, firewall rules, and
   that PostgreSQL is not publicly reachable.
10. Create and verify the first production backup.

**Gate D:** source/image SHA, module state, database, filestore, and business
workflows are all verified. Only then remove maintenance mode.

## 10. Rollback plan

Keep these items until production is accepted:

- the previous application image tag/digest;
- the pre-deployment PostgreSQL dump;
- the matching pre-deployment filestore archive;
- checksums for both backup generations;
- the previous production Compose/configuration files.

If migration or acceptance fails:

1. re-enable maintenance mode;
2. stop Odoo;
3. select the previous image tag;
4. restore the pre-deployment database and its matching filestore together;
5. start the previous stack;
6. verify login, one core workflow, one attachment, and logs;
7. document the failed step before another attempt.

Never roll back only the image after a module upgrade has changed the database
schema. Image, database, and filestore must be returned to a compatible set.

## 11. Ongoing release procedure

For every later release:

1. develop on a branch;
2. review and test;
3. ensure the working tree is clean;
4. build and scan an image tagged with the Git SHA;
5. test that image without source bind mounts;
6. back up database and filestore;
7. rehearse upgrades in staging;
8. deploy the immutable image;
9. run only required module upgrades;
10. complete verification and retain a tested rollback set.

## 12. Immediate actions, in order

1. Review and commit the intended localhost changes; this is the immediate
   blocker.
2. Add `.dockerignore`.
3. Create a production Compose file with no addon bind mounts.
4. Build and inspect an immutable custom image from a clean clone.
5. Capture and restore the matched database plus filestore in staging.
6. run module upgrades and business acceptance tests.
7. provision TLS, firewall, secrets, persistent storage, and backups.
8. perform the final maintenance-window migration.
9. verify and keep the rollback set.

