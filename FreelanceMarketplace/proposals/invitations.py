"""
Invitations: an employer asks a freelancer to send a proposal for an open project.

An invitation gives no extra rights. The freelancer answers by sending a normal
proposal (the trigger of migration 013 then marks the invitation) or by declining.
"""
from django.db import transaction
from django.utils import timezone

from accounts.models import is_admin
from notifications import services as notifications
from projects.models import Project

from .models import Invitation, Proposal

MAX_PER_PROJECT = 20  # against mass invitations


class InvitationError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def invitable_projects(employer, freelancer):
    """The employer's open projects this person was neither invited to nor applied to."""
    return (
        Project.objects.filter(employer=employer, status=Project.Status.OPEN)
        .exclude(invitations__freelancer=freelancer)
        .exclude(proposals__freelancer=freelancer)
        .order_by("-created_at")
    )


def invitable_freelancer_ids(employer, freelancer_ids):
    """Ids among freelancer_ids that can still be invited to at least one open project."""
    freelancer_ids = [pk for pk in freelancer_ids if pk != employer.pk]
    open_ids = set(
        Project.objects.filter(employer=employer, status=Project.Status.OPEN).values_list("pk", flat=True)
    )
    if not open_ids or not freelancer_ids:
        return set()
    taken = {pk: set() for pk in freelancer_ids}
    rows = list(
        Invitation.objects.filter(project_id__in=open_ids, freelancer_id__in=freelancer_ids)
        .values_list("freelancer_id", "project_id")
    ) + list(
        Proposal.objects.filter(project_id__in=open_ids, freelancer_id__in=freelancer_ids)
        .values_list("freelancer_id", "project_id")
    )
    for freelancer_id, project_id in rows:
        taken[freelancer_id].add(project_id)
    return {pk for pk, projects in taken.items() if projects != open_ids}


def invite_note(employer, freelancer, invitable, sent):
    """Why the invite form is hidden. Empty when the employer can still send an invite."""
    if invitable:
        return ""
    if not Project.objects.filter(employer=employer, status=Project.Status.OPEN).exists():
        return "no_open_project"
    if Proposal.objects.filter(
        project__employer=employer, project__status=Project.Status.OPEN, freelancer=freelancer
    ).exists():
        return "already_applied"
    if sent:
        return "already_invited"
    return "cannot_invite"


@transaction.atomic
def invite(project_id, employer, freelancer, message=""):
    # the lock makes parallel requests wait, so the checks below stay true
    project = (
        Project.objects.select_for_update().filter(pk=project_id, employer=employer).first()
    )
    if project is None or project.status != Project.Status.OPEN:
        raise InvitationError("فقط برای پروژه‌ی باز خودتان می‌توانید دعوت بفرستید.")
    if freelancer.pk == employer.pk or is_admin(freelancer) or not freelancer.is_active:
        raise InvitationError("این کاربر را نمی‌توان دعوت کرد.")
    if Proposal.objects.filter(project=project, freelancer=freelancer).exists():
        raise InvitationError("این کاربر برای این پروژه پیشنهاد فرستاده است.")
    if Invitation.objects.filter(project=project, freelancer=freelancer).exists():
        raise InvitationError("این کاربر را قبلاً به این پروژه دعوت کرده‌اید.")
    if Invitation.objects.filter(project=project).count() >= MAX_PER_PROJECT:
        raise InvitationError(f"برای هر پروژه حداکثر {MAX_PER_PROJECT} دعوت می‌توان فرستاد.")
    invitation = Invitation.objects.create(
        project=project, freelancer=freelancer, message=message.strip()
    )
    notifications.on_invitation(project, invitation)
    return invitation


@transaction.atomic
def decline(invitation_id):
    invitation = Invitation.objects.select_for_update().get(pk=invitation_id)
    if invitation.status != Invitation.Status.PENDING:
        raise InvitationError("این دعوت دیگر در انتظار پاسخ نیست.")
    invitation.status = Invitation.Status.DECLINED
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=["status", "responded_at"])
    notifications.on_invitation_declined(invitation.project, invitation)
    return invitation
