from datetime import timedelta

from django.db import models
from django.utils import timezone


class Interview(models.Model):
    """A talk before hiring: the employer offers times, the freelancer picks one."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "در انتظار انتخاب زمان"
        SCHEDULED = "scheduled", "زمان تعیین شد"
        DECLINED = "declined", "ردشده"
        CANCELLED = "cancelled", "لغوشده"

    id = models.BigAutoField(primary_key=True)
    proposal = models.ForeignKey(
        "proposals.Proposal", on_delete=models.DO_NOTHING, related_name="interviews"
    )
    location = models.CharField(max_length=300)
    note = models.TextField(blank=True, default="")
    duration_minutes = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PROPOSED)
    starts_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "interviews"
        ordering = ["-created_at", "-id"]

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.duration_minutes) if self.starts_at else None

    @property
    def is_active(self):
        """Still waiting for a time, or scheduled and not over yet."""
        if self.status == self.Status.PROPOSED:
            return True
        return self.status == self.Status.SCHEDULED and self.ends_at > timezone.now()


class InterviewSlot(models.Model):
    """One of the times the employer offered. Never changed."""

    id = models.BigAutoField(primary_key=True)
    interview = models.ForeignKey(Interview, on_delete=models.DO_NOTHING, related_name="slots")
    starts_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "interview_slots"
        ordering = ["starts_at"]
