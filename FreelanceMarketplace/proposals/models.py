from django.conf import settings
from django.db import models

from projects.models import Project


class Proposal(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار"
        ACCEPTED = "accepted", "پذیرفته‌شده"
        REJECTED = "rejected", "ردشده"
        WITHDRAWN = "withdrawn", "انصراف‌داده‌شده"

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(
        Project,
        on_delete=models.DO_NOTHING,
        db_column="project_id",
        related_name="proposals",
    )
    freelancer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="freelancer_id",
        related_name="proposals",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    cover_letter = models.TextField()
    estimated_days = models.IntegerField(null=True, blank=True)
    estimated_hours = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = "proposals"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.freelancer_id} → {self.project_id}"