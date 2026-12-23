from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User

DEMO_PASSWORD = "Demo@12345"
DEMO_EMAILS = [
    "admin@marketplace.test",
    "ali.rezaei@example.com",
    "sara.karimi@example.com",
    "reza.mohammadi@example.com",
    "negar.hosseini@example.com",
]


class Command(BaseCommand):
    help = "Sets a known password on the seed users (development and demos only)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="also when DEBUG is off")

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("فقط در حالت DEBUG مجاز است.")
        for email in DEMO_EMAILS:
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                self.stdout.write(f"پیدا نشد: {email}")
                continue
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
            self.stdout.write(f"OK: {email}")
