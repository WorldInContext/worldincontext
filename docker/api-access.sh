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
