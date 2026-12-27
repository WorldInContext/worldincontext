#!/bin/sh
# Create or update the account of the API: it can only read the columns of the manifest.
# Uses the PG* variables of an administrator, API_DB_USER and API_DB_PASSWORD.
set -eu
grants=$(worldincontext-api grants "$API_DB_USER")
psql --quiet --set ON_ERROR_STOP=1 --single-transaction \
    --set role="$API_DB_USER" --set password="$API_DB_PASSWORD" <<SQL
SELECT format('CREATE ROLE %I', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" LOGIN PASSWORD :'password';
-- Forget the columns that left the manifest.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM :"role";
$grants
SQL
echo "The account $API_DB_USER can read the columns of the manifest, and nothing else."
