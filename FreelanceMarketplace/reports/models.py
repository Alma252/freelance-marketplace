from django.conf import settings
from django.db import models

from projects.models import Project


class Report(models.Model):
    """A violation report about another user OR a project (exactly one of them)."""

    class Reason(models.TextChoices):
        FRAUD = "fraud", "کلاهبرداری یا درخواست پرداخت خارج از سایت"
        SPAM = "spam", "تبلیغ یا هرزنامه"
        ABUSE = "abuse", "توهین یا آزار"
        INAPPROPRIATE = "inappropriate", "محتوای نامناسب یا غیرقانونی"
        OTHER = "other", "مورد دیگر"

    class Status(models.TextChoices):
        OPEN = "open", "در انتظار بررسی"
        RESOLVED = "resolved", "تأیید و رسیدگی شد"
        DISMISSED = "dismissed", "رد شد"

    id = models.BigAutoField(primary_key=True)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="sent_reports"
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING,
        null=True, blank=True, related_name="received_reports",
    )
    project = models.ForeignKey(
        Project, on_delete=models.DO_NOTHING, null=True, blank=True, related_name="reports"
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    description = models.TextField(max_length=2000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    admin_note = models.TextField(blank=True, default="")
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, db_column="handled_by",
        null=True, blank=True, related_name="handled_reports",
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "reports"
        ordering = ["-created_at", "-id"]

    @property
    def target_label(self):
        if self.project_id:
            return f"پروژه‌ی «{self.project.title}»"
        return f"کاربر {self.target_user.get_full_name()}"

    @property
    def accused(self):
        """The person responsible: the reported user or the owner of the project."""
        return self.project.employer if self.project_id else self.target_user

    def __str__(self):
        return f"{self.reason}: {self.target_label}"
