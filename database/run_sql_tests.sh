#!/usr/bin/env bash
# Runs the SQL tests of the migrations. Each file rolls back, so no data is changed.
# Usage: ./database/run_sql_tests.sh <database>
set -euo pipefail
db="${1:?usage: $0 <database>}"
dir="$(cd "$(dirname "$0")" && pwd)"
for name in lifecycle messages deliveries reviews profile; do
  psql -X -q -d "$db" -v ON_ERROR_STOP=1 -f "$dir/tests_$name.sql"
done
