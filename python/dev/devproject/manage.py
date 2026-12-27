import os
import sys

import psycopg
from django.core.management import execute_from_command_line
from psycopg import sql


def create_database():
    from django.conf import settings

    database = settings.DATABASES["default"]
    try:
        server = psycopg.connect(
            host=database["HOST"],
            port=database["PORT"],
            user=database["USER"],
            password=database["PASSWORD"],
            dbname="postgres",
            autocommit=True,
        )
    except psycopg.OperationalError as error:
        sys.exit(f"{error}\nIs PostgreSQL running? Try: docker compose up -d --wait (in python/)")
    with server:
        name = database["NAME"]
        if not server.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone():
            server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            print(f"Created database {name}")


def create_admin():
    from django.contrib.auth import get_user_model
    from django.db import connection

    User = get_user_model()
    if User._meta.db_table not in connection.introspection.table_names():
        return  # e.g. "migrate --plan" on an empty database
    if not User.objects.filter(is_superuser=True).exists():
        User.objects.create_superuser("admin", "admin@example.com", "admin")
        print("Created superuser admin / admin (development only)")


def main():
    """Django's manage.py, except that ``migrate`` also creates the database and an admin.

    This lives here rather than in a signal or a command so that neither the published
    packages nor the test databases can ever get the default account.
    """
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
    migrating = sys.argv[1:2] == ["migrate"] and not {"-h", "--help"} & set(sys.argv)
    if migrating:
        create_database()
    execute_from_command_line(sys.argv)
    if migrating:
        create_admin()
