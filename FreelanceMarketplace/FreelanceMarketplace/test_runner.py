import logging

from django.conf import settings
from django.db import connections
from django.db.models.signals import pre_migrate
from django.test.runner import DiscoverRunner

from .dbschema import update_schema


def _update_schema_before_migrate(using, **kwargs):
    update_schema(connections[using])


class SQLSchemaRunner(DiscoverRunner):
    """
    Creates the test database from the real SQL scripts, so the tests also run
    against the real constraints and triggers.
    """

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        # independent of .env: no `collectstatic`, no cache table, no call to a real model
        settings.STORAGES = {
            **settings.STORAGES,
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
        settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
        settings.AI_BASE_URL = ""
        settings.SECURE_SSL_REDIRECT = False
        # many tests expect a 403 or 404; those warnings would hide real problems
        logging.getLogger("django.request").setLevel(logging.ERROR)

    def setup_databases(self, **kwargs):
        pre_migrate.connect(_update_schema_before_migrate, dispatch_uid="load-sql-schema")
        try:
            return super().setup_databases(**kwargs)
        finally:
            pre_migrate.disconnect(dispatch_uid="load-sql-schema")
