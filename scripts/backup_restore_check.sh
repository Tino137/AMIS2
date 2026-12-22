#!/usr/bin/env bash
set -euo pipefail

: "${AMIS_DATABASE_URL:?AMIS_DATABASE_URL must be set}"
: "${AMIS_RESTORE_DATABASE_URL:?AMIS_RESTORE_DATABASE_URL must point to an isolated empty restore database}"

command -v pg_dump >/dev/null
command -v pg_restore >/dev/null
command -v psql >/dev/null

backup_file="${AMIS_BACKUP_FILE:-amis-restore-drill.dump}"
umask 077
pg_dump --format=custom --no-owner --no-acl --file="$backup_file" "${AMIS_PG_DUMP_URL:-$AMIS_DATABASE_URL}"
pg_restore --exit-on-error --clean --if-exists --no-owner --no-acl --dbname="${AMIS_PG_RESTORE_URL:-$AMIS_RESTORE_DATABASE_URL}" "$backup_file"

source_tables="$(psql "${AMIS_PG_DUMP_URL:-$AMIS_DATABASE_URL}" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
restored_tables="$(psql "${AMIS_PG_RESTORE_URL:-$AMIS_RESTORE_DATABASE_URL}" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
test "$source_tables" = "$restored_tables"
psql "$AMIS_RESTORE_DATABASE_URL" -v ON_ERROR_STOP=1 -c "SELECT 1" >/dev/null
printf 'Restore verification passed. public table count: %s\n' "$restored_tables"
