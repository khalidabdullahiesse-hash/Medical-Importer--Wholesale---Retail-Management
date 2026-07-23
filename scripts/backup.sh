#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*)
    export MSYS_NO_PATHCONV=1
    export MSYS2_ARG_CONV_EXCL='*'
    ;;
esac

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "Error: .env is missing. Copy .env.example to .env and set secure values." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

: "${POSTGRES_USER:?POSTGRES_USER is required in .env}"
: "${ODOO_DB_NAME:?ODOO_DB_NAME is required in .env}"

if [[ ! "$ODOO_DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "Error: ODOO_DB_NAME may contain only letters, numbers, and underscores." >&2
  exit 1
fi

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_dir="${1:-backups/$timestamp}"
database_backup="$backup_dir/${ODOO_DB_NAME}.dump"
filestore_backup="$backup_dir/${ODOO_DB_NAME}-filestore.tar.gz"
manifest="$backup_dir/SHA256SUMS"
odoo_was_running=false

mkdir -p "$backup_dir"
chmod 700 "$backup_dir" 2>/dev/null || true

if docker compose ps --status running --services | grep -qx odoo; then
  odoo_was_running=true
  echo "Stopping Odoo briefly to create a consistent database/filestore pair..."
  docker compose stop odoo
fi

restart_odoo() {
  if [[ "$odoo_was_running" == true ]]; then
    docker compose up -d odoo
  fi
}
trap restart_odoo EXIT

docker compose up -d db
echo "Backing up PostgreSQL database '$ODOO_DB_NAME'..."
docker compose exec -T db \
  pg_dump --username "$POSTGRES_USER" --dbname "$ODOO_DB_NAME" \
  --format=custom --compress=9 --no-owner --no-acl > "$database_backup"

if ! docker compose run --rm --no-deps odoo \
  test -d "/var/lib/odoo/filestore/$ODOO_DB_NAME"; then
  echo "Error: filestore '/var/lib/odoo/filestore/$ODOO_DB_NAME' was not found." >&2
  rm -f "$database_backup"
  exit 1
fi

echo "Backing up Odoo filestore '$ODOO_DB_NAME'..."
docker compose run --rm --no-deps -T odoo \
  tar -C /var/lib/odoo/filestore -czf - "$ODOO_DB_NAME" > "$filestore_backup"

(
  cd "$backup_dir"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$(basename "$database_backup")" "$(basename "$filestore_backup")"
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$(basename "$database_backup")" "$(basename "$filestore_backup")"
  else
    echo "Error: sha256sum or shasum is required to write checksums." >&2
    exit 1
  fi > "$(basename "$manifest")"
)

echo
echo "Backup completed:"
echo "  Database:  $database_backup"
echo "  Filestore: $filestore_backup"
echo "  Checksums: $manifest"
echo "Transfer all three files through an encrypted, access-controlled channel."
