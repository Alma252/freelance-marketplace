"""
Disputes between the two parties of a contract.

While a dispute is open the project is frozen: nothing can be delivered, approved
or cancelled. An admin ends it by ruling for one side; the ruling moves the project
to its final status and the database (migration 014) moves the money.
"""
from django.db import transaction
from django.utils import timezone

from accounts.models import is_admin
from notifications import services as notifications
from projects.lifecycle import ARBITER, MESSAGING_STATUSES, transition_project
from projects.models import Project
from proposals.models import Proposal
from workspace.models import Delivery

from .models import Dispute

MIN_REASON, MAX_REASON = 10, 3000


class DisputeError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def open_dispute_of(project):
    return Dispute.objects.filter(project=project, status=Dispute.Status.OPEN).first()


def _parties(project):
    freelancer_id = Proposal.objects.filter(
        project=project, status=Proposal.Status.ACCEPTED
    ).values_list("freelancer_id", flat=True).first()
    return project.employer_id, freelancer_id


def _lock_project(project_id):
    return Project.objects.select_for_update().get(pk=project_id)


@transaction.atomic
def open_dispute(project_id, user, reason):
    project = _lock_project(project_id)
    employer_id, freelancer_id = _parties(project)
    reason = reason.strip()
    if user.pk not in (employer_id, freelancer_id):
        raise DisputeError("فقط دو طرف قرارداد می‌توانند اختلاف ثبت کنند.")
    if project.status not in MESSAGING_STATUSES:  # the statuses of a running contract
        raise DisputeError("در این وضعیت پروژه نمی‌توان اختلاف ثبت کرد.")
    if not MIN_REASON <= len(reason) <= MAX_REASON:
        raise DisputeError("شرح اختلاف باید بین ۱۰ تا ۳۰۰۰ نویسه باشد.")
    if open_dispute_of(project):
        raise DisputeError("برای این پروژه یک اختلاف باز ثبت شده است.")
    dispute = Dispute.objects.create(project=project, opened_by=user, reason=reason)
    other = freelancer_id if user.pk == employer_id else employer_id
    notifications.on_dispute_opened(project, dispute, other)
    return dispute


@transaction.atomic
def withdraw_dispute(project_id, user):
    project = _lock_project(project_id)
    dispute = open_dispute_of(project)
    if dispute is None or dispute.opened_by_id != user.pk:
        raise DisputeError("اختلاف بازی که شما ثبت کرده باشید وجود ندارد.")
    dispute.status = Dispute.Status.WITHDRAWN
    dispute.save(update_fields=["status"])
    notifications.on_dispute_closed(project, dispute, _parties(project))


@transaction.atomic
def resolve_dispute(dispute_id, admin, outcome, note):
    note = note.strip()
    if not is_admin(admin):
        raise DisputeError("فقط مدیر می‌تواند رأی صادر کند.")
    if outcome not in Dispute.Outcome.values:
        raise DisputeError("نتیجه‌ی رأی را انتخاب کنید.")
    if not note or len(note) > 2000:
        raise DisputeError("دلیل رأی را بنویسید (حداکثر ۲۰۰۰ نویسه).")
    project = _lock_project(
        Dispute.objects.values_list("project_id", flat=True).get(pk=dispute_id)
    )
    dispute = Dispute.objects.select_for_update().get(pk=dispute_id)
    if dispute.status != Dispute.Status.OPEN:
        raise DisputeError("این اختلاف قبلاً بسته شده است.")

    dispute.status = Dispute.Status.RESOLVED
    dispute.outcome, dispute.admin_note, dispute.resolved_by = outcome, note, admin
    dispute.save(update_fields=["status", "outcome", "admin_note", "resolved_by"])

    parties = _parties(project)  # read before a cancellation changes anything
    if outcome == Dispute.Outcome.FREELANCER:
        Delivery.objects.filter(
            project=project, status=Delivery.Status.PENDING_REVIEW
        ).update(status=Delivery.Status.APPROVED, reviewed_at=timezone.now())
        transition_project(project.pk, Project.Status.COMPLETED, ARBITER)
    else:
        transition_project(project.pk, Project.Status.CANCELLED, ARBITER)
    notifications.on_dispute_closed(project, dispute, parties)
    return dispute
