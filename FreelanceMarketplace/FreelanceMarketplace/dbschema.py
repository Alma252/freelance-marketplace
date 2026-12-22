"""
Builds the PostgreSQL schema from the SQL scripts in `database/`.

The tables are `managed = False`, so `manage.py migrate` does not create them.
This module applies schema.sql and the numbered migrations, in order, to an EMPTY
database. It never touches a database that already has a `users` table, because
schema.sql starts by dropping the tables it owns.
"""
from pathlib import Path

from django.conf import settings

DATABASE_DIR = Path(
    getattr(settings, "SQL_SCHEMA_DIR", settings.BASE_DIR.parent / "database")
)


def sql_files():
    """schema.sql first, then migrations/NNN*.sql by name (002, 003a, 003b, ...)."""
    migrations = sorted((DATABASE_DIR / "migrations").glob("[0-9][0-9][0-9]*.sql"))
    return [DATABASE_DIR / "schema.sql", *migrations]


def schema_exists(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.users') IS NOT NULL")
        return cursor.fetchone()[0]


def load_schema(connection):
    """Returns the names of the applied files ([] if the schema already exists)."""
    if schema_exists(connection):
        return []
    applied = []
    for path in sql_files():
        with connection.cursor() as cursor:
            # no params: "%" inside RAISE EXCEPTION messages is left alone
            cursor.execute(path.read_text(encoding="utf-8"))
        applied.append(path.name)
    return applied
