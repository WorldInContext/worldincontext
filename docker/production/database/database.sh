#!/bin/bash
# The database on the server, and its encrypted backups. See README.md.
#   create              Create what is missing: the account of Django, and its empty database
#   daily               Back up every day at BACKUP_TIME, and try a restoration every month
#   now                 Back up
#   list                List the backups, by their date
#   try                 Restore the last backup in another database, then delete it
#   restore [date]      Replace the database and the files by a backup, the last one by default. The
#                       files are those of the sources, and the DKIM key
#   env [date]          Show the .env of a backup
#   import              Replace the database by the dump of another computer, read from the input.
#                       Its accounts are disabled, as their passwords can be public
# Uses the PG* variables of an administrator, and the RESTIC_* ones.
set -euo pipefail

database=worldincontext
owner=wic_django
export PGOPTIONS="--client-min-messages=warning"

sql() {
    psql --no-psqlrc --quiet --tuples-only --no-align --set ON_ERROR_STOP=1 "$@"
}

# PostGIS needs an administrator. Everything else belongs to Django, which is not one.
new_database() {
    createdb --owner "$owner" "$1"
    sql --dbname "$1" --command "CREATE EXTENSION postgis"
}

create() {
    sql --dbname postgres --set password="${WIC_DJANGO_PASSWORD:?}" <<SQL
SELECT 'CREATE ROLE $owner' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$owner') \\gexec
ALTER ROLE $owner LOGIN PASSWORD :'password';
SQL
    if [ -z "$(sql --dbname postgres --command "SELECT 1 FROM pg_database WHERE datname = '$database'")" ]; then
        new_database "$database"
    fi
    echo "$database is ready."
}

# Read a dump in a new database, deleted at the end unless it has taken the place of the current one.
# As Django, so that a dump never runs as an administrator.
load() {
    create
    trap "dropdb --if-exists --force $1" EXIT
    dropdb --if-exists --force "$1"
    new_database "$1"
    PGUSER=$owner PGPASSWORD=$WIC_DJANGO_PASSWORD pg_restore --dbname "$1" --no-owner \
        --no-privileges --exit-on-error
    vacuumdb --quiet --analyze-only "$1"
}

# The current database is only deleted once the new one is complete.
replace() {
    dropdb --if-exists --force "$database"
    sql --dbname postgres --command "ALTER DATABASE $1 RENAME TO $database"
    echo "$database is replaced. Start the suite: it gives the API its rights again."
}

# A backup is two snapshots with the same date as a tag: the database, then the files. It is complete
# once it has its files, so a database alone is what an interrupted backup left.
dates_of() {
    restic snapshots --json --tag "$1" | grep --only-matching --extended-regexp '[0-9]{8}T[0-9]{6}Z' | sort --unique
}

# The date given if this backup is complete, or the last one.
complete() {
    found=$(dates_of files | if [ -n "${1:-}" ]; then grep --line-regexp --fixed-strings "$1"; else tail -1; fi) || true
    if [ -z "$found" ]; then
        echo "There is no complete backup${1:+ of $1}. See: database.sh list" >&2
        exit 1
    fi
    echo "$found"
}

dump_of() {
    restic dump --quiet --tag "database,$1" latest /worldincontext.dump
}

now() {
    status=0
    restic cat config > /dev/null || status=$?
    # 10: there is no repository yet.
    if [ "$status" = 10 ]; then restic init; fi
    restic unlock --quiet  # what a stopped backup left
    # Not compressed by pg_dump, so that restic only sends what changed. new_database adds PostGIS.
    start=$(date +%s)
    date=$(date --utc --date "@$start" +%Y%m%dT%H%M%SZ)
    # The same time for both, so that "forget" always keeps or deletes them together.
    time=$(date --date "@$start" "+%F %T")
    restic backup --quiet --tag "database,$date" --time "$time" --stdin-filename worldincontext.dump \
        --stdin-from-command -- pg_dump --format=custom --compress=0 \
        --exclude-extension=postgis "$database"
    restic backup --quiet --tag "files,$date" --time "$time" /files
    # Read first, as an error must stop here: without the files, every database would look alone.
    databases=$(dates_of database)
    files=$(dates_of files)
    for alone in $(comm -23 <(echo "$databases") <(echo "$files")); do
        restic forget --quiet --tag "database,$alone" --unsafe-allow-remove-all
    done
    restic forget --quiet --group-by paths --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
    restic check --quiet --read-data-subset=3%
    echo "Backed up: $date, in $RESTIC_REPOSITORY."
}

try() {
    # The backups and the database share the disk of the server, which must not be full.
    needed=$(sql --dbname postgres --command "SELECT pg_database_size('$database') / 1024 * 3 / 2")
    if [ "$(df --output=avail /backups | tail -1)" -lt "$needed" ]; then
        echo "Not enough free disk to try a restoration." >&2
        exit 1
    fi
    date=$(complete)
    load restore_trial < <(dump_of "$date")
    count="SELECT count(*) FROM django_migrations"
    test "$(sql --dbname restore_trial --command "$count")" -gt 0
    size=$(sql --dbname postgres --command "SELECT pg_size_pretty(pg_database_size('restore_trial'))")
    echo "The backup $date can be restored: $size."
}

daily() {
    touch /tmp/last-success  # the health check gives the first backup a day
    while true; do
        next=$(date --date "${BACKUP_TIME:-03:00}" +%s)
        if [ "$next" -le "$(date +%s)" ]; then next=$(date --date "tomorrow ${BACKUP_TIME:-03:00}" +%s); fi
        echo "Next backup on $(date --date "@$next" --iso-8601=seconds)."
        sleep $((next - $(date +%s))) & wait $!
        # In another process: "set -e" has no effect in a condition.
        if "$0" now && { [ "$(date +%d)" != 01 ] || "$0" try; }; then
            touch /tmp/last-success
            if [ -n "${BACKUP_PING_URL:-}" ]; then
                curl --fail --silent --show-error --retry 3 --max-time 30 --output /dev/null \
                    "$BACKUP_PING_URL" || true
            fi
        else
            echo "THE BACKUP FAILED." >&2
        fi
    done
}

case ${1:-} in
    create | daily | now | try) "$1" ;;
    list) dates_of files ;;
    restore)
        date=$(complete "${2:-}")
        load restored < <(dump_of "$date")
        restic restore --quiet --tag "files,$date" latest --target / --exclude /files/env
        replace restored
        echo "Restored: $date, the database and the files."
        ;;
    env)
        date=$(complete "${2:-}")
        restic dump --quiet --tag "files,$date" latest /files/env
        ;;
    import)
        load restored
        sql --dbname restored --command "UPDATE auth_user SET is_active = false, password = '!'"
        replace restored
        ;;
    *)
        sed -n '2,/^set/{/^#/s/^# \{0,1\}//p}' "$0" >&2
        exit 1
        ;;
esac
