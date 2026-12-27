#!/bin/sh
# Create the two databases that the tests of worldincontext-api copy, with Django's migrations:
# wic_empty, and wic_demo with the demonstration data. Existing ones are deleted first.
# Uses the PG* variables, and a Python environment with the packages of python/backoffice.
set -eu
cd "$(dirname "$0")/../../python/backoffice"
export PGHOST="${PGHOST:-localhost}" PGUSER="${PGUSER:-postgres}" PGPASSWORD="${PGPASSWORD:-postgres}"
for name in wic_empty wic_demo; do
    psql -q -d postgres -c "DROP DATABASE IF EXISTS $name WITH (FORCE)"
done
PGDATABASE=wic_empty python manage.py migrate --verbosity 0
psql -q -d postgres -c "CREATE DATABASE wic_demo TEMPLATE wic_empty"
PGDATABASE=wic_demo python manage.py demo
