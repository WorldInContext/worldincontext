#!/bin/sh
# Create or update the two accounts of the API. wic_api runs the queries and only reads the columns
# of the manifest. wic_auth signs users in and creates their accounts, so that no query can ever read
# a password.
# Uses the PG* variables of an administrator. The passwords are WIC_API_PASSWORD and
# WIC_AUTH_PASSWORD. Without them, for development, each password is the name.
set -eu

give_access() {
    role=$1 password=$2
    shift 2
    grants=$(for kind; do worldincontext-api "$kind" "$role" || exit; done)
    psql --quiet --set ON_ERROR_STOP=1 --single-transaction --set role="$role" \
        --set password="$password" <<SQL
SELECT format('CREATE ROLE %I', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role') \\gexec
ALTER ROLE :"role" LOGIN PASSWORD :'password';
-- Forget the rights that left the manifest.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM :"role";
$grants
SQL
    echo "$role is ready."
}

give_access wic_api "${WIC_API_PASSWORD:-wic_api}" grants
give_access wic_auth "${WIC_AUTH_PASSWORD:-wic_auth}" auth-grants sign-up-grants email-grants

# For the queries of the API only. The database is on an SSD, where reading a row by its index costs
# little more than reading the whole table, and compiling a query often takes longer than running it.
psql --quiet --set ON_ERROR_STOP=1 --single-transaction <<SQL
ALTER ROLE wic_api SET random_page_cost = 1.1;
ALTER ROLE wic_api SET jit = off;
ALTER ROLE wic_api SET work_mem = '32MB';
SQL
