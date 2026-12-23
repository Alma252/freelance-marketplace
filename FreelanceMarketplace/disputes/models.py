"""Table of migration 015."""
from django.conf import settings
from django.db import models


class Dispute(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "در انتظار رأی مدیر"
        RESOLVED = "resolved", "رأی صادر شد"
        WITHDRAWN = "withdrawn", "پس‌گرفته‌شده"

    class Outcome(models.TextChoices):
        FREELANCER = "freelancer", "به نفع فریلنسر (تکمیل پروژه و پرداخت)"
        EMPLOYER = "employer", "به نفع کارفرما (لغو پروژه و بازگشت مبلغ)"

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(
        "projects.Project", on_delete=models.DO_NOTHING, related_name="disputes"
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING,
        db_column="opened_by", related_name="+",
    )
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    outcome = models.CharField(max_length=10, choices=Outcome.choices, null=True, blank=True)
    admin_note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, null=True, blank=True,
        db_column="resolved_by", related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "disputes"
        ordering = ["-created_at", "-id"]
