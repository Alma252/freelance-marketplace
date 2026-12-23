import os
import uuid

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from disputes.models import Dispute
from notifications import services as notifications
from projects.lifecycle import (
    DELIVERABLE_STATUSES,
    EMPLOYER,
    FREELANCER,
    SYSTEM,
    transition_project,
)
from projects.models import Project
from proposals.models import Milestone

from .models import Delivery, RevisionRequest
from .storage import private_storage


class DeliveryError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def _lock_project(project_id):
    return Project.objects.select_for_update().get(pk=project_id)


def _require_no_dispute(project):
    if Dispute.objects.filter(project=project, status=Dispute.Status.OPEN).exists():
        raise DeliveryError("این پروژه اختلاف باز دارد و تا رأی مدیر متوقف است.")


def submit_delivery(project_id, freelancer, *, title, description, result_url, uploaded):
    """
    The chosen freelancer delivers (a new version of) the work.
    Creates the Delivery and moves the project to `submitted` in ONE transaction.
    The uploaded file is saved first under a random name and removed again if the
    database part fails.
    """
    stored_path = None
    if uploaded is not None:
        ext = os.path.splitext(uploaded.name)[1].lower()
        stored_path = private_storage.save(
            f"deliveries/{project_id}/{uuid.uuid4().hex}{ext}", uploaded
        )
    try:
        with transaction.atomic():
            project = _lock_project(project_id)
            _require_no_dispute(project)
            if project.status not in DELIVERABLE_STATUSES:
                raise DeliveryError("در این وضعیت پروژه امکان تحویل کار وجود ندارد.")
            last = (
                Delivery.objects.filter(project=project).aggregate(m=Max("version_no"))["m"]
                or 0
            )
            delivery = Delivery.objects.create(
                project=project,
                freelancer=freelancer,
                version_no=last + 1,
                title=title,
                description=description,
                result_url=result_url,
                file_path=stored_path,
                file_name=os.path.basename(uploaded.name)[:255] if uploaded else None,
                file_size=uploaded.size if uploaded else None,
            )
            transition_project(project.pk, Project.Status.SUBMITTED, FREELANCER)
            notifications.on_delivery(project, delivery)
    except Exception:
        if stored_path:
            private_storage.delete(stored_path)
        raise
    return delivery


def _lock_pending_delivery(project_id, delivery_id):
    project = _lock_project(project_id)
    delivery = Delivery.objects.select_for_update().get(pk=delivery_id, project_id=project_id)
    _require_no_dispute(project)
    if project.status != Project.Status.SUBMITTED:
        raise DeliveryError("پروژه در وضعیت «تحویل‌داده‌شده» نیست.")
    if delivery.status != Delivery.Status.PENDING_REVIEW:
        raise DeliveryError("این تحویل قبلاً بررسی شده است.")
    return project, delivery


def unpaid_milestones(project):
    return Milestone.objects.filter(
        offer__contract__project=project, paid_at__isnull=True
    ).order_by("position")


def approve_delivery(project_id, delivery_id):
    """
    The employer approves the delivery. It pays the next milestone, if there are
    any; while milestones are left the project goes back to `in_progress`,
    otherwise it becomes `completed`. Returns True if the project is completed.
    """
    with transaction.atomic():
        project, delivery = _lock_pending_delivery(project_id, delivery_id)
        delivery.status = Delivery.Status.APPROVED
        delivery.reviewed_at = timezone.now()
        delivery.save(update_fields=["status", "reviewed_at"])
        remaining = list(unpaid_milestones(project))
        if remaining:
            milestone = remaining.pop(0)
            milestone.paid_at, milestone.delivery = delivery.reviewed_at, delivery
            milestone.save(update_fields=["paid_at", "delivery"])  # the trigger pays it
            notifications.on_milestone_approved(project, milestone, delivery.freelancer_id)
        if remaining:
            transition_project(project.pk, Project.Status.IN_PROGRESS, SYSTEM)
            return False
        transition_project(project.pk, Project.Status.COMPLETED, EMPLOYER)
        notifications.on_delivery_approved(project, delivery)
        return True


def request_revision(project_id, delivery_id, employer, description):
    """The employer asks for changes -> the project becomes `requested_revision`."""
    with transaction.atomic():
        project, delivery = _lock_pending_delivery(project_id, delivery_id)
        delivery.status = Delivery.Status.REVISION_REQUESTED
        delivery.reviewed_at = timezone.now()
        delivery.save(update_fields=["status", "reviewed_at"])
        RevisionRequest.objects.create(
            delivery=delivery, employer=employer, description=description
        )
        transition_project(project.pk, Project.Status.REQUESTED_REVISION, EMPLOYER)
        notifications.on_revision_requested(project, delivery, description)
