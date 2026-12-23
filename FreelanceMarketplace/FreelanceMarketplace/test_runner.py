from django.db import connections
from django.db.models.signals import pre_migrate
from django.test.runner import DiscoverRunner

from .dbschema import load_schema


def _load_schema_before_migrate(using, **kwargs):
    load_schema(connections[using])


class SQLSchemaRunner(DiscoverRunner):
    """
    Creates the test database from the real SQL scripts, so the tests also run
    against the real constraints and triggers. The schema must exist BEFORE
    `migrate`, because django_admin_log has a foreign key to `users`.
    """

    def setup_databases(self, **kwargs):
        pre_migrate.connect(_load_schema_before_migrate, dispatch_uid="load-sql-schema")
        try:
            return super().setup_databases(**kwargs)
        finally:
            pre_migrate.disconnect(dispatch_uid="load-sql-schema")
