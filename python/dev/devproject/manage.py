import os
import sys

from django.conf import settings
from django.core.management import execute_from_command_line


def create_database():
    """Create the configured database if its server does not have it. SQLite needs nothing."""
    import django
    from django.db import OperationalError, connection

    django.setup()  # The PostGIS backend needs it
    if connection.vendor == "sqlite":
        return
    name = connection.settings_dict["NAME"]
    query = {
        "postgresql": "SELECT 1 FROM pg_database WHERE datname = %s",
        "mysql": "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
    }[connection.vendor]
    try:
        with connection._nodb_cursor() as cursor:
            cursor.execute(query, [name])
            if cursor.fetchone():
                return
            cursor.execute(f"CREATE DATABASE {connection.ops.quote_name(name)}")
    except OperationalError as error:
        sys.exit(
            f"{error}\nIs the server running? Try: docker compose up -d --wait (in python/)"
        )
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

    The admin has a public password: it is only created with ``DEBUG``.

    This lives here rather than in a signal or a command so that neither the published
    packages nor the test databases can ever get the default account.
    """
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
    migrating = sys.argv[1:2] == ["migrate"] and not {"-h", "--help"} & set(sys.argv)
    if migrating:
        create_database()
    execute_from_command_line(sys.argv)
    if migrating and settings.DEBUG:
        create_admin()
