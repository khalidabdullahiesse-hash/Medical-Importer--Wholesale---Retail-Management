#!/bin/sh
set -eu

runtime_config="/tmp/odoo-runtime.conf"
base_config="${ODOO_BASE_CONFIG:-/etc/odoo/odoo.conf}"

if [ ! -r "$base_config" ]; then
  echo "Odoo base configuration is not readable: $base_config" >&2
  exit 1
fi

for value in "${ODOO_ADMIN_PASSWD:?ODOO_ADMIN_PASSWD is required}" \
  "${ODOO_DB_NAME:?ODOO_DB_NAME is required}" \
  "${HOST:?HOST is required}" \
  "${PORT:?PORT is required}" \
  "${USER:?USER is required}" \
  "${PASSWORD:?PASSWORD is required}"; do
  case "$value" in
    *'
'*)
      echo "Odoo runtime configuration values must not contain newlines." >&2
      exit 1
      ;;
  esac
done

case "$ODOO_DB_NAME" in
  *[!A-Za-z0-9_]*)
    echo "ODOO_DB_NAME may contain only letters, numbers, and underscores." >&2
    exit 1
    ;;
esac

cp "$base_config" "$runtime_config"
{
  printf '\nadmin_passwd = %s\n' "$ODOO_ADMIN_PASSWD"
  printf 'db_host = %s\n' "$HOST"
  printf 'db_port = %s\n' "$PORT"
  printf 'db_user = %s\n' "$USER"
  printf 'db_password = %s\n' "$PASSWORD"
  printf 'dbfilter = ^%s$\n' "$ODOO_DB_NAME"
} >> "$runtime_config"
chmod 600 "$runtime_config"

exec /entrypoint.sh odoo --config="$runtime_config" --database="$ODOO_DB_NAME"
