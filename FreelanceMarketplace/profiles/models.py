from django.conf import settings
from django.db import models

from projects.models import Skill

# Gregorian months in Persian, used for work-history periods
MONTHS = [
    "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
    "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر",
]


class Profile(models.Model):
    class Availability(models.TextChoices):
        AVAILABLE = "available", "آماده‌ی همکاری"
        LIMITED = "limited", "ظرفیت محدود"
        UNAVAILABLE = "unavailable", "فعلاً در دسترس نیستم"

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="user_id",
        related_name="profile",
    )
    professional_title = models.CharField(max_length=150, null=True, blank=True)
    bio = models.TextField(null=True, blank=True)
    location = models.CharField(max_length=150, null=True, blank=True)
    avatar_path = models.CharField(max_length=500, null=True, blank=True)
    hourly_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    availability = models.CharField(
        max_length=20, choices=Availability.choices, default=Availability.AVAILABLE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    skills = models.ManyToManyField(
        Skill,
        db_table="user_skills",
        related_name="profiles",
    )

    class Meta:
        managed = False
        db_table = "profiles_user"


class PortfolioItem(models.Model):
    id = models.BigAutoField(primary_key=True)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.DO_NOTHING,
        db_column="profile_id",
        related_name="portfolio_items",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(null=True, blank=True)
    project_url = models.CharField(max_length=500, null=True, blank=True)
    image_path = models.CharField(max_length=500, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "portfolio_items"
        ordering = ["-created_at", "-id"]


class WorkExperience(models.Model):
    id = models.BigAutoField(primary_key=True)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.DO_NOTHING,
        db_column="profile_id",
        related_name="work_experiences",
    )
    position = models.CharField(max_length=150)
    company = models.CharField(max_length=150)
    start_year = models.SmallIntegerField()
    start_month = models.SmallIntegerField()
    end_year = models.SmallIntegerField(null=True, blank=True)
    end_month = models.SmallIntegerField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "work_experiences"
        ordering = ["-start_year", "-start_month", "-id"]

    @property
    def is_current(self):
        return self.end_year is None

    @property
    def period(self):
        start = f"{MONTHS[self.start_month - 1]} {self.start_year}"
        if self.end_year is None:
            return f"{start} — اکنون"
        return f"{start} — {MONTHS[self.end_month - 1]} {self.end_year}"


class Education(models.Model):
    id = models.BigAutoField(primary_key=True)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.DO_NOTHING,
        db_column="profile_id",
        related_name="educations",
    )
    school = models.CharField(max_length=150)
    degree = models.CharField(max_length=150)
    field_of_study = models.CharField(max_length=150, null=True, blank=True)
    start_year = models.SmallIntegerField()
    end_year = models.SmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "educations"
        ordering = ["-start_year", "-id"]

    @property
    def period(self):
        return f"{self.start_year} — {self.end_year or 'در حال تحصیل'}"


class Certificate(models.Model):
    id = models.BigAutoField(primary_key=True)
    profile = models.ForeignKey(
        Profile,
        on_delete=models.DO_NOTHING,
        db_column="profile_id",
        related_name="certificates",
    )
    title = models.CharField(max_length=200)
    issuer = models.CharField(max_length=200, null=True, blank=True)
    issued_date = models.DateField(null=True, blank=True)
    expires_date = models.DateField(null=True, blank=True)
    credential_url = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        managed = False
        db_table = "certificates"
        ordering = ["-issued_date", "-id"]

    @property
    def period(self):
        parts = []
        if self.issued_date:
            parts.append(f"صدور: {self.issued_date:%Y/%m/%d}")
        if self.expires_date:
            parts.append(f"انقضا: {self.expires_date:%Y/%m/%d}")
        return " · ".join(parts)