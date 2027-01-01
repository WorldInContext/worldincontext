#!/bin/sh
# Write .env, with new secrets: sh setup.sh app.my-domain.org [my-domain.org]
# The second name is the one of the e-mails, if it is not the same.
set -eu

domain=${1:?usage: sh setup.sh <domain of the application> [<domain of the e-mails>]}
mail_domain=${2:-$domain}
for name in "$domain" "$mail_domain"; do
    case $name in
        *[!a-z0-9.-]* | .* | -* | *..*)
            echo "$name is not a domain, such as app.my-domain.org" >&2
            exit 1
            ;;
    esac
done
cd "$(dirname "$0")"
if [ -e .env ]; then
    echo ".env already exists. New secrets would no longer open the database: change it by hand." >&2
    exit 1
fi

secret() {
    od -An -N32 -tx1 /dev/urandom | tr -d ' \n'
}

# A quarter of the memory for PostgreSQL, which counts on the files kept by Linux for the rest.
memory=$(awk '/^MemTotal/ { print int($2 / 1024) }' /proc/meminfo)

umask 077
cat > .env <<EOF
# Written by setup.sh. Keep a copy in a safe place, and never publish it.
DOMAIN=$domain
MAIL_DOMAIN=$mail_domain
EMAIL_SENDER=bonjour@$mail_domain
# Starts our own mail server. Remove it to use another one: see README.md.
COMPOSE_PROFILES=smtp

SECRET_KEY=$(secret)
EMAIL_API_SECRET=$(secret)
POSTGRES_PASSWORD=$(secret)
WIC_DJANGO_PASSWORD=$(secret)
WIC_API_PASSWORD=$(secret)
WIC_AUTH_PASSWORD=$(secret)

# Opens the backups. Without it, they are lost: keep it elsewhere too.
BACKUP_PASSWORD=$(secret)

DB_SHARED_BUFFERS=$((memory / 4))MB
DB_CACHE_SIZE=$((memory / 2))MB
EOF
echo "Written: $(pwd)/.env"
