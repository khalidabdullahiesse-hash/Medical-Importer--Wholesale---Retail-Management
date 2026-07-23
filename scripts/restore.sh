#!/usr/bin/env bash
set -Eeuo pipefail

case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*)
    export MSYS_NO_PATHCONV=1
    export MSYS2_ARG_CONV_EXCL='*'
    ;;
esac

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

usage() {
  echo "Usage: $0 path/to/database.dump path/to/filestore.tar.gz" >&2
}

if [[ $# -ne 2 ]]; then
  usage
  exit 2
fi
if [[ ! -f .env ]]; then
  echo "Error: .env is missing. Copy .env.example to .env and set secure values." >&2
  exit 1
fi

database_backup="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
filestore_backup="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
[[ -r "$database_backup" ]] || { echo "Error: cannot read $database_backup" >&2; exit 1; }
[[ -r "$filestore_backup" ]] || { echo "Error: cannot read $filestore_backup" >&2; exit 1; }

set -a
# shellcheck disable=SC1091
source .env
set +a

: "${POSTGRES_USER:?POSTGRES_USER is required in .env}"
: "${POSTGRES_DB:?POSTGRES_DB is required in .env}"
: "${ODOO_DB_NAME:?ODOO_DB_NAME is required in .env}"

if [[ ! "$ODOO_DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "Error: ODOO_DB_NAME may contain only letters, numbers, and underscores." >&2
  exit 1
fi
if [[ "$ODOO_DB_NAME" == "$POSTGRES_DB" ]]; then
  echo "Error: POSTGRES_DB must be a maintenance database different from ODOO_DB_NAME." >&2
  exit 1
fi

echo "This will replace database and filestore '$ODOO_DB_NAME'."
if [[ "${RESTORE_CONFIRM:-}" != "$ODOO_DB_NAME" ]]; then
  if [[ ! -t 0 ]]; then
    echo "Error: non-interactive restore requires RESTORE_CONFIRM=$ODOO_DB_NAME." >&2
    exit 1
  fi
  read -r -p "Type the database name '$ODOO_DB_NAME' to continue: " confirmation
  [[ "$confirmation" == "$ODOO_DB_NAME" ]] || { echo "Restore cancelled."; exit 1; }
fi

docker compose up -d db

echo "Validating PostgreSQL archive..."
docker compose exec -T db pg_restore --list < "$database_backup" >/dev/null

echo "Validating filestore archive..."
invalid_path="$(
  tar -tzf "$filestore_backup" |
    awk -v db="$ODOO_DB_NAME" '
      $0 != db && $0 != db "/" && index($0, db "/") != 1 { print; exit }
      $0 ~ /(^|\/)\.\.(\/|$)/ || $0 ~ /^\// { print; exit }
    '
)"
if [[ -n "$invalid_path" ]]; then
  echo "Error: filestore archive contains an unexpected path: $invalid_path" >&2
  exit 1
fi
invalid_type="$(tar -tvzf "$filestore_backup" | awk 'substr($1, 1, 1) !~ /[-d]/ { print $1; exit }')"
if [[ -n "$invalid_type" ]]; then
  echo "Error: filestore archive contains a link or unsupported entry type: $invalid_type" >&2
  exit 1
fi

echo "Staging the filestore archive in the Odoo volume..."
docker compose run --rm --no-deps -T odoo \
  sh -c '
    stage="/var/lib/odoo/filestore/.restore-$1"
    rm -rf "$stage"
    mkdir -p "$stage"
    tar -C "$stage" -xzf -
    test -d "$stage/$1"
  ' sh "$ODOO_DB_NAME" < "$filestore_backup"

docker compose stop odoo 2>/dev/null || true

echo "Replacing PostgreSQL database '$ODOO_DB_NAME'..."
docker compose exec -T db \
  dropdb --username "$POSTGRES_USER" --if-exists --force "$ODOO_DB_NAME"
docker compose exec -T db \
  createdb --username "$POSTGRES_USER" --owner "$POSTGRES_USER" "$ODOO_DB_NAME"
docker compose exec -T db \
  pg_restore --username "$POSTGRES_USER" --dbname "$ODOO_DB_NAME" \
  --no-owner --no-acl --exit-on-error < "$database_backup"

echo "Replacing Odoo filestore '$ODOO_DB_NAME'..."
docker compose run --rm --no-deps -T odoo \
  sh -c '
    target="/var/lib/odoo/filestore/$1"
    stage="/var/lib/odoo/filestore/.restore-$1"
    rm -rf "$target"
    mv "$stage/$1" "$target"
    rmdir "$stage"
  ' sh "$ODOO_DB_NAME"

docker compose up -d odoo
echo
echo "Restore completed. Open http://${ODOO_HTTP_BIND:-127.0.0.1}:${ODOO_HTTP_PORT:-8070}"
