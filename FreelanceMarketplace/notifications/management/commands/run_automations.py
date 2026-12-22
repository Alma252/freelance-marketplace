import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from notifications.automations import run_all


class Command(BaseCommand):
    help = "Runs the automations: queued e-mails, deadline reminders, weekly report."

    def add_arguments(self, parser):
        parser.add_argument(
            "--loop", type=int, metavar="SECONDS",
            help="keep running, with this pause between two runs (default: run once)",
        )

    def handle(self, *args, **options):
        pause = options["loop"]
        if pause is not None and pause < 1:
            raise CommandError("--loop must be at least 1 second")
        try:
            while True:
                result = run_all()
                if pause is None or any(v != 0 for v in result.values()):
                    self.stdout.write(
                        ", ".join(
                            f"{k}: {'error' if v is None else v}" for k, v in result.items()
                        )
                    )
                    self.stdout.flush()
                if pause is None:
                    if None in result.values():
                        raise CommandError("At least one automation failed (see the log).")
                    return
                close_old_connections()  # survive a database restart
                time.sleep(pause)
        except KeyboardInterrupt:
            self.stdout.write("stopped")
