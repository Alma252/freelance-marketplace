from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from projects.models import Project
from proposals.models import Proposal

from .models import Message


def party_projects(user):
    """Projects whose workspace `user` belongs to (as employer or chosen freelancer)."""
    return Project.objects.filter(
        Q(employer=user, proposals__status=Proposal.Status.ACCEPTED)
        | Q(proposals__status=Proposal.Status.ACCEPTED, proposals__freelancer=user)
    )


def incoming_unread(user):
    """Unread messages sent TO `user` (in workspaces where the user is a participant)."""
    return (
        Message.objects.filter(read_at__isnull=True)
        .exclude(sender=user)
        .annotate(
            i_am_freelancer=Exists(
                Proposal.objects.filter(
                    project=OuterRef("project"),
                    status=Proposal.Status.ACCEPTED,
                    freelancer=user,
                )
            )
        )
        .filter(Q(project__employer=user) | Q(i_am_freelancer=True))
    )


def unread_by_project(user):
    rows = (
        incoming_unread(user)
        .order_by()
        .values("project_id")
        .annotate(n=Count("id"))
        .values_list("project_id", "n")
    )
    return dict(rows)


def mark_read(message_ids):
    return Message.objects.filter(pk__in=message_ids, read_at__isnull=True).update(
        read_at=timezone.now()
    )