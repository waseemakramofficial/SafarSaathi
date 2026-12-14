#!/usr/bin/env bash
# Usage: DB_URL=postgresql://postgres:pass@localhost:5432/safarsaathi_test ./run_schema_tests.sh
# Applies schema + seeds to an EMPTY database and runs the assertions (all changes rolled back).
set -euo pipefail
cd "$(dirname "$0")/.."
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f 001_schema.sql
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f 002_seed.sql
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f 004_increment1b.sql
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f tests/schema_test.sql 2>&1 | grep -E "PASS|FAIL|ERROR"
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f tests/increment1b_test.sql 2>&1 | grep -E "PASS|FAIL|ERROR"
