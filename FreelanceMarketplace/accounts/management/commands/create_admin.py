import os
from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from accounts.models import Admin, User


class Command(BaseCommand):
    help = "Creates an account for the admin panel. Password: ADMIN_PASSWORD or typed in."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--first-name", default="مدیر")
        parser.add_argument("--last-name", default="سیستم")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User(email=email, first_name=options["first_name"], last_name=options["last_name"])
        password = os.environ.get("ADMIN_PASSWORD") or getpass("Password: ")
        try:
            validate_email(email)
            validate_password(password, user)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages)) from e
        # an existing account is refused: it may own projects, which an admin cannot have
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError("این ایمیل قبلاً ثبت شده است.")
        with transaction.atomic():
            user.set_password(password)
            user.save()
            Admin.objects.create(user=user, granted_at=timezone.now())
        self.stdout.write(f"OK: {email}")
