#!/usr/bin/env bash
# Applies database/migrations/NNN*.sql in order. Every file is safe to re-run.
# Usage: ./database/apply_migrations.sh <database>   (connection: PGHOST, PGUSER, PGPASSWORD, ...)
set -euo pipefail
db="${1:?usage: $0 <database>}"
dir="$(cd "$(dirname "$0")" && pwd)"
for file in "$dir"/migrations/[0-9][0-9][0-9]*.sql; do
  echo "==> $(basename "$file")"
  PGOPTIONS="${PGOPTIONS:-} -c client_min_messages=warning" \
    psql -X -q -d "$db" -v ON_ERROR_STOP=1 -f "$file"
done
