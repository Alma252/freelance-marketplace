"""
Builds and updates the PostgreSQL schema from the SQL scripts in `database/`.

The tables are `managed = False`, so `manage.py migrate` does not create them.
`update_schema` runs schema.sql (only on an EMPTY database, because it starts by
dropping the tables it owns) and then every numbered migration that is not yet in
the table `schema_migrations`. A database that was made by hand has no such table;
its migrations run once more, which is harmless: each file is safe to re-run.
"""
from pathlib import Path

from django.conf import settings

DATABASE_DIR = Path(
    getattr(settings, "SQL_SCHEMA_DIR", settings.BASE_DIR.parent / "database")
)
LOCK_ID = 7203115  # any fixed number: two servers must not update at the same time


def migration_files():
    """migrations/NNN*.sql by name (002, 003a, 003b, ...)."""
    return sorted((DATABASE_DIR / "migrations").glob("[0-9][0-9][0-9]*.sql"))


def schema_exists(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.users') IS NOT NULL")
        return cursor.fetchone()[0]


def _run(connection, path):
    with connection.cursor() as cursor:
        # no params: "%" inside RAISE EXCEPTION messages is left alone
        cursor.execute(path.read_text(encoding="utf-8"))


def update_schema(connection, sample_data=False):
    """Returns the names of the files that were run."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_lock(%s)", [LOCK_ID])
    try:
        applied = []
        if not schema_exists(connection):
            first = ["schema.sql", "seed.sql"] if sample_data else ["schema.sql"]
            for name in first:
                _run(connection, DATABASE_DIR / name)
                applied.append(name)
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            cursor.execute("SELECT name FROM schema_migrations")
            done = {row[0] for row in cursor.fetchall()}
        for path in migration_files():
            if path.name in done:
                continue
            _run(connection, path)
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO schema_migrations (name) VALUES (%s)", [path.name])
            applied.append(path.name)
        return applied
    finally:
        # a failed file leaves an aborted transaction open; closing also frees the lock
        connection.close()
