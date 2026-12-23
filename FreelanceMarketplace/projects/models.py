from django.conf import settings
from django.db import models


class Category(models.Model):
    id = models.BigAutoField(primary_key=True)
    title = models.CharField(max_length=150)

    class Meta:
        managed = False
        db_table = "categories"
        ordering = ["title"]

    def __str__(self):
        return self.title


class Skill(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        managed = False
        db_table = "skills"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProjectQuerySet(models.QuerySet):
    def public(self):
        """Open projects of active employers: what visitors and freelancers can find."""
        return self.filter(status=Project.Status.OPEN, employer__status="active")


class Project(models.Model):
    class PricingType(models.TextChoices):
        FIXED = "fixed", "قیمت ثابت"
        HOURLY = "hourly", "ساعتی"

    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        OPEN = "open", "باز"
        IN_PROGRESS = "in_progress", "در حال انجام"
        SUBMITTED = "submitted", "تحویل‌داده‌شده"
        REQUESTED_REVISION = "requested_revision", "نیازمند اصلاح"
        COMPLETED = "completed", "تکمیل‌شده"
        CANCELLED = "cancelled", "لغوشده"

    id = models.BigAutoField(primary_key=True)
    employer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="employer_id",
        related_name="projects",
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    pricing_type = models.CharField(max_length=10, choices=PricingType.choices)
    budget = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    deadline = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    categories = models.ManyToManyField(
        Category, db_table="project_categories", related_name="projects"
    )
    skills = models.ManyToManyField(
        Skill, db_table="project_skills", related_name="projects"
    )

    objects = ProjectQuerySet.as_manager()

    class Meta:
        managed = False
        db_table = "projects"
        ordering = ["-created_at"]

    @property
    def is_public(self):
        """Same rule as ProjectQuerySet.public()."""
        return self.status == self.Status.OPEN and self.employer.is_active

    def __str__(self):
        return self.title

class ProjectEmbedding(models.Model):
    """The vector of a project for semantic search (see projects/semantic.py)."""

    project = models.OneToOneField(
        Project, on_delete=models.CASCADE, primary_key=True, related_name="embedding"
    )
    model = models.CharField(max_length=100)
    content_hash = models.CharField(max_length=64)
    vector = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = "project_embeddings"


class SavedProject(models.Model):
    """A project that a user put aside (private to that user)."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_projects"
    )
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="saves")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "saved_projects"
        ordering = ["-created_at", "-id"]
