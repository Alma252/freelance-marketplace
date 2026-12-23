from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

from FreelanceMarketplace.dbschema import update_schema


class Command(BaseCommand):
    help = "Creates or updates all tables. Safe to run at every start; keeps existing data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--demo", action="store_true",
            help="fill a NEW database with sample data and demo accounts (known passwords)",
        )

    def handle(self, *args, **options):
        applied = update_schema(connection, sample_data=options["demo"])
        for name in applied:
            self.stdout.write(f"applied: {name}")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("createcachetable", verbosity=0)
        if "seed.sql" in applied:
            call_command("set_demo_passwords", force=True)
        self.stdout.write("database is ready")
