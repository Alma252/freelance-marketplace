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
    # set while the freelancer is on the employer's shortlist (never shown to the freelancer)
    shortlisted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "proposals"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.freelancer_id} → {self.project_id}"


class Offer(models.Model):
    """The final terms an employer sends to a freelancer. Immutable once sent."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار پاسخ"
        ACCEPTED = "accepted", "پذیرفته‌شده"
        DECLINED = "declined", "ردشده توسط فریلنسر"
        WITHDRAWN = "withdrawn", "پس‌گرفته‌شده"
        VOIDED = "voided", "نامعتبر"

    id = models.BigAutoField(primary_key=True)
    proposal = models.ForeignKey(
        Proposal,
        on_delete=models.DO_NOTHING,
        db_column="proposal_id",
        related_name="offers",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    duration_days = models.IntegerField(null=True, blank=True)
    terms = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "offers"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"offer {self.pk} ({self.status})"


class Contract(models.Model):
    """Created when an offer is accepted; at most one per project. Immutable."""

    id = models.BigAutoField(primary_key=True)
    project = models.OneToOneField(
        Project,
        on_delete=models.DO_NOTHING,
        db_column="project_id",
        related_name="contract",
    )
    offer = models.OneToOneField(
        Offer,
        on_delete=models.DO_NOTHING,
        db_column="offer_id",
        related_name="contract",
    )
    signed_at = models.DateTimeField(auto_now_add=True)
    due_date = models.DateField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "contracts"
        ordering = ["-signed_at"]

    def __str__(self):
        return f"contract of project {self.project_id}"

class Invitation(models.Model):
    """An employer asks a freelancer to send a proposal for an open project."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار پاسخ"
        APPLIED = "applied", "پیشنهاد فرستاده شد"
        DECLINED = "declined", "ردشده"

    id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(Project, on_delete=models.DO_NOTHING, related_name="invitations")
    freelancer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="invitations"
    )
    message = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "invitations"
        ordering = ["-created_at", "-id"]


class Milestone(models.Model):
    """One paid stage of an offer. Fixed when the offer is sent; paid in order."""

    id = models.BigAutoField(primary_key=True)
    offer = models.ForeignKey(Offer, on_delete=models.DO_NOTHING, related_name="milestones")
    position = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_at = models.DateTimeField(null=True, blank=True)
    delivery = models.OneToOneField(
        "workspace.Delivery", null=True, blank=True,
        on_delete=models.DO_NOTHING, related_name="milestone",
    )

    class Meta:
        managed = False
        db_table = "milestones"
        ordering = ["position"]
