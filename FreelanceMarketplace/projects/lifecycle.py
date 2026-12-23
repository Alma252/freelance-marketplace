"""
Single place that knows how a project may change status.

Rules here mirror the trigger `projects_validate` in the database (migration 003b):
the database is the last line of defence, this module gives clean error messages,
role checks and row locking. No view should assign `project.status` directly;
every status change goes through `transition_project`.
"""
from django.db import transaction

from disputes.models import Dispute
from notifications import services as notifications
from wallet import services as wallet

from .models import Project

S = Project.Status

# employer / freelancer: the chosen participant who may trigger the change
# admin: may only take down an open project (after a violation report)
# system: only internal code (e.g. accepting a proposal) may trigger it
# arbiter: an admin ruling on a dispute (disputes/services.py)
EMPLOYER, FREELANCER, ADMIN, SYSTEM = "employer", "freelancer", "admin", "system"
ARBITER = "arbiter"

# (from, to) -> roles allowed to perform it
TRANSITIONS = {
    (S.DRAFT, S.OPEN): {EMPLOYER},
    (S.DRAFT, S.CANCELLED): {EMPLOYER},
    (S.OPEN, S.IN_PROGRESS): {SYSTEM},
    (S.OPEN, S.CANCELLED): {EMPLOYER, ADMIN},
    (S.IN_PROGRESS, S.SUBMITTED): {FREELANCER},
    (S.IN_PROGRESS, S.CANCELLED): {EMPLOYER, ARBITER},
    (S.IN_PROGRESS, S.COMPLETED): {ARBITER},
    (S.SUBMITTED, S.COMPLETED): {EMPLOYER, ARBITER},
    (S.SUBMITTED, S.IN_PROGRESS): {SYSTEM},  # a milestone was approved, others are left
    (S.SUBMITTED, S.REQUESTED_REVISION): {EMPLOYER},
    (S.SUBMITTED, S.CANCELLED): {EMPLOYER, ARBITER},
    (S.REQUESTED_REVISION, S.SUBMITTED): {FREELANCER},
    (S.REQUESTED_REVISION, S.CANCELLED): {EMPLOYER, ARBITER},
    (S.REQUESTED_REVISION, S.COMPLETED): {ARBITER},
}

FINAL_STATUSES = (S.COMPLETED, S.CANCELLED)
# statuses in which the employer and the chosen freelancer share a workspace
WORKSPACE_STATUSES = (S.IN_PROGRESS, S.SUBMITTED, S.REQUESTED_REVISION, S.COMPLETED)

# statuses in which the two parties may exchange messages (history stays readable afterwards)
MESSAGING_STATUSES = (S.IN_PROGRESS, S.SUBMITTED, S.REQUESTED_REVISION)

# statuses in which the chosen freelancer may submit (a new version of) the work
DELIVERABLE_STATUSES = (S.IN_PROGRESS, S.REQUESTED_REVISION)


class LifecycleError(Exception):
    """Base class; `str(e)` is a Persian message that is safe to show to the user."""


class IllegalTransition(LifecycleError):
    pass


class TransitionNotPermitted(LifecycleError):
    pass


def can_transition(old, new):
    return (old, new) in TRANSITIONS


def allowed_targets(status, role=None):
    """Statuses reachable from `status` (optionally only those `role` may trigger)."""
    return [
        new
        for (old, new), roles in TRANSITIONS.items()
        if old == status and (role is None or role in roles)
    ]


def transition_project(project_id, new_status, role):
    """
    Move a project to `new_status` on behalf of `role`.

    Locks the project row (SELECT ... FOR UPDATE) so two concurrent requests cannot
    both pass the check, validates the transition and the role, saves, and returns
    the fresh Project. Raises IllegalTransition / TransitionNotPermitted.
    Safe to call inside an outer `transaction.atomic()` (it then joins it).
    """
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project_id)
        key = (project.status, new_status)
        roles = TRANSITIONS.get(key)
        if roles is None:
            raise IllegalTransition(
                "تغییر وضعیت پروژه از «%s» به «%s» مجاز نیست."
                % (project.get_status_display(), Project.Status(new_status).label)
            )
        if role not in roles:
            raise TransitionNotPermitted("شما مجاز به انجام این عملیات نیستید.")
        cancelled = new_status == Project.Status.CANCELLED
        # read before the trigger rejects the pending proposals
        freelancer_ids = (
            list(
                project.proposals.filter(status__in=("pending", "accepted"))
                .values_list("freelancer_id", flat=True)
            )
            if cancelled
            else []
        )
        if Dispute.objects.filter(project=project, status=Dispute.Status.OPEN).exists():
            raise IllegalTransition(
                "این پروژه اختلاف باز دارد و تا رأی مدیر تغییر نمی‌کند."
            )
        if cancelled and role != ARBITER and wallet.cancel_blocked(project):
            raise IllegalTransition(
                "کار تحویل شده و مبلغ قرارداد در امانت است، پس لغو یک‌طرفه ممکن نیست."
            )
        closing = new_status in FINAL_STATUSES
        held = wallet.held_escrow(project) if closing else None
        project.status = new_status
        project.save(update_fields=["status"])
        if cancelled:
            notifications.on_project_cancelled(project, freelancer_ids)
            if role == ADMIN:
                notifications.on_project_removed_by_admin(project)
        wallet.project_closed(project, held)
        return project
