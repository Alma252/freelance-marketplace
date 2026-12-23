from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        PROPOSAL = "proposal", "پیشنهاد"
        MESSAGE = "message", "پیام"
        OFFER = "offer", "قرارداد"
        PROJECT = "project", "پروژه"
        DELIVERY = "delivery", "تحویل کار"
        REVIEW = "review", "نظر"
        DEADLINE = "deadline", "یادآوری مهلت"
        REPORT = "report", "گزارش مدیریتی"
        MODERATION = "moderation", "گزارش تخلف"
        INTERVIEW = "interview", "مصاحبه"

    class EmailStatus(models.TextChoices):
        NONE = "none", "بدون ایمیل"
        PENDING = "pending", "در صف"
        SENT = "sent", "ارسال‌شده"
        FAILED = "failed", "ناموفق"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="user_id",
        related_name="notifications",
    )
    kind = models.CharField(max_length=40, choices=Kind.choices)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    url = models.CharField(max_length=500, blank=True, default="")
    dedupe_key = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(
        max_length=10, choices=EmailStatus.choices, default=EmailStatus.NONE
    )
    email_attempts = models.SmallIntegerField(default=0)
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "notifications"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.kind} → {self.user_id}"
