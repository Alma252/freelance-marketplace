from django.conf import settings
from django.db import models

from projects.models import Project


class Conversation(models.Model):
    """
    Private conversation between a project's employer and ONE freelancer who sent a
    proposal. It starts before the contract and continues in the workspace.
    """

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(
        Project,
        on_delete=models.DO_NOTHING,
        db_column="project_id",
        related_name="conversations",
    )
    freelancer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="freelancer_id",
        related_name="conversations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "conversations"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.freelancer_id} @ {self.project_id}"


class Message(models.Model):
    id = models.BigAutoField(primary_key=True)
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.DO_NOTHING,
        db_column="conversation_id",
        related_name="messages",
    )
    # always the project of the conversation (composite foreign key in migration 008)
    project = models.ForeignKey(
        Project,
        on_delete=models.DO_NOTHING,
        db_column="project_id",
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="sender_id",
        related_name="sent_messages",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "messages"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.sender_id} @ {self.project_id}"


class Delivery(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", "در انتظار بررسی"
        APPROVED = "approved", "تأییدشده"
        REVISION_REQUESTED = "revision_requested", "نیازمند اصلاح"

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(
        Project,
        on_delete=models.DO_NOTHING,
        db_column="project_id",
        related_name="deliveries",
    )
    freelancer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="freelancer_id",
        related_name="deliveries",
    )
    version_no = models.IntegerField()
    title = models.CharField(max_length=200)
    description = models.TextField()
    result_url = models.CharField(max_length=500, null=True, blank=True)
    file_path = models.CharField(max_length=500, null=True, blank=True)
    file_name = models.CharField(max_length=255, null=True, blank=True)
    file_size = models.BigIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_REVIEW
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "deliveries"
        ordering = ["-version_no"]

    def __str__(self):
        return f"project {self.project_id} v{self.version_no}"


class RevisionRequest(models.Model):
    id = models.BigAutoField(primary_key=True)
    delivery = models.OneToOneField(
        Delivery,
        on_delete=models.DO_NOTHING,
        db_column="delivery_id",
        related_name="revision_request",
    )
    employer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="employer_id",
        related_name="revision_requests",
    )
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "revision_requests"
        ordering = ["created_at"]