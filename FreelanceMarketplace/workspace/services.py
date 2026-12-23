from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from projects.models import Project
from proposals.models import Proposal

from .models import Conversation, Message


def party_projects(user):
    """Projects whose workspace `user` belongs to (as employer or chosen freelancer)."""
    return Project.objects.filter(
        Q(employer=user, proposals__status=Proposal.Status.ACCEPTED)
        | Q(proposals__status=Proposal.Status.ACCEPTED, proposals__freelancer=user)
    )


def incoming_unread(user):
    """Unread messages sent TO `user`, in all of their conversations."""
    return (
        Message.objects.filter(read_at__isnull=True)
        .filter(Q(project__employer=user) | Q(conversation__freelancer=user))
        .exclude(sender=user)
    )


def unread_by_project(user):
    """{project_id: n} for workspaces: only the conversation with the chosen freelancer."""
    rows = (
        incoming_unread(user)
        .filter(
            Exists(
                Proposal.objects.filter(
                    project=OuterRef("project"),
                    freelancer=OuterRef("conversation__freelancer"),
                    status=Proposal.Status.ACCEPTED,
                )
            )
        )
        .order_by()
        .values("project_id")
        .annotate(n=Count("id"))
        .values_list("project_id", "n")
    )
    return dict(rows)


def user_conversations(user):
    """
    All conversations of `user`, latest activity first, with `last_body`, `last_at`,
    `unread` and `proposal_status`. A conversation the employer opened but has not
    written in yet is hidden from the freelancer.
    """
    last = Message.objects.filter(conversation=OuterRef("pk")).order_by("-created_at", "-id")
    return (
        Conversation.objects.filter(Q(project__employer=user) | Q(freelancer=user))
        .select_related(
            "project__employer__profile", "freelancer__profile"
        )
        .annotate(
            last_body=Subquery(last.values("body")[:1]),
            last_at=Subquery(last.values("created_at")[:1]),
            unread=Count(
                "messages",
                filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=user),
            ),
            proposal_status=Subquery(
                Proposal.objects.filter(
                    project=OuterRef("project"), freelancer=OuterRef("freelancer")
                ).values("status")[:1]
            ),
        )
        .exclude(Q(last_at__isnull=True) & ~Q(project__employer=user))
        .order_by(Coalesce(F("last_at"), F("created_at")).desc(), "-id")
    )


def mark_read(message_ids):
    return Message.objects.filter(pk__in=message_ids, read_at__isnull=True).update(
        read_at=timezone.now()
    )
