# Medical Base

`medical_base` is the shared data foundation for the medical importer,
wholesale, and retail addons. It adds medical identification, regulatory,
storage, classification, manufacturer, and import-licence fields without
reimplementing Odoo's native lot, expiry, FEFO, or stock functionality.

## Installation

1. Copy `medical_base` into a directory listed in Odoo's `addons_path`.
2. Restart Odoo and update the Apps list.
3. Install from Apps, or run:

```bash
./odoo-bin -i medical_base -d <db_name> --stop-after-init
```

With Docker Compose (adjust the executable path to match the image):

```bash
docker compose exec odoo odoo -i medical_base -d <db_name> --stop-after-init
```

To upgrade an existing installation, replace `-i` with `-u`.

## Run this repository with Docker

From the repository root:

```bash
docker compose up --build -d
docker compose logs -f odoo
```

The initial Compose setup creates the `medical_db` database. Open
<http://127.0.0.1:8070> after the Odoo log reports that the HTTP service is
running. The development master password is `admin`.

Install or upgrade the module with only one Odoo process accessing the module
registry:

```bash
docker compose stop odoo
docker compose run --rm odoo odoo -d medical_db -u medical_base --stop-after-init
docker compose up -d odoo
```

Do not run `docker compose exec odoo odoo -u ...` while the main Odoo process
is active. Two processes updating the module list concurrently can produce a
PostgreSQL serialization failure.

Stop the services without deleting data:

```bash
docker compose down
```

Delete the development database and filestore for a completely clean start:

```bash
docker compose down -v
```

## Configuration

- The default company is configured for **Kenya**, with Kenyan shillings
  (**KES**) as its currency and **Africa/Nairobi** as the administrator's
  timezone. Existing street and city address details are left unchanged.

- Create therapeutic categories under **Inventory → Configuration → Products → Therapeutic Categories**.
- Mark relevant contacts as manufacturers or pharmaceutical suppliers on the
  **Sales & Purchase** tab. Their **Medical / Import Info** page then becomes visible.
- Complete the **Medical Info** tab on each applicable product.

## Operational coverage

- Medical product master data: registration, manufacturer, ATC/GTIN, dosage,
  pack size, shelf life, storage, prescription/controlled status, pricing and
  quality-document requirements.
- Licensed business partners: importer, wholesaler, pharmacy, hospital,
  laboratory and manufacturer classifications, licence expiries and responsible
  pharmacist details.
- Import shipments: permits, invoices, logistics, customs milestones, shipment
  batches/expiry dates, landed-cost components, documents and cold-chain status.
- Lot quality: quarantine, sampling, release, rejection and recall status with
  CoA and laboratory references.
- Compliance documents, warehouse/shipment temperature logs with automatic
  excursion flags, and formal product recall tracking.

Odoo Inventory remains the source of truth for stock, traceability, warehouses,
reordering and transfers. Purchase remains the source of truth for supplier
orders. Configure products with lot tracking and expiration-date controls to use
FEFO operations alongside the medical quality fields supplied here.

## Kenyan starter medicine catalog

Installing the module creates a curated starter set of common generic medicine
templates drawn from the **Kenya Essential Medicines List 2023 (KEML 2023)**.
The national list identifies essential medicines but does not
rank them by sales or use, so the starter set must not be interpreted as demand
data or prescribing advice.

Seeded products intentionally have a zero sales price and an indicative
estimated cost in KES per stated stock unit. These estimates are not official
KEMSA prices and must be replaced by current supplier quotations. Products have no brand,
manufacturer, supplier, pack configuration, registration number, or regulatory
dates. Verify and complete those fields against the actual EFDA-authorized
product before purchasing or selling it. Records are loaded with `noupdate=1`,
so upgrading the module will not overwrite changes made by users.
