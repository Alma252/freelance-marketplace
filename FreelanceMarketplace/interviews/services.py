"""
Interview scheduling: the employer offers times for a pending proposal and the
freelancer picks one.

The views decide WHO may call a function; these functions decide WHEN it is allowed.
The triggers of migration 017 enforce the same rules in the database. Locks are
taken in the order used for hiring: project, proposal, then the rest.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from notifications import services as notifications
from projects.models import Project
from proposals.models import Proposal

from .models import Interview, InterviewSlot

MAX_SLOTS = 3
DURATIONS = (15, 30, 45, 60)  # minutes
MIN_NOTICE = timedelta(hours=1)
MAX_AHEAD = timedelta(days=60)


class InterviewError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def _lock(proposal_id):
    project_id = Proposal.objects.values_list("project_id", flat=True).get(pk=proposal_id)
    project = Project.objects.select_for_update().get(pk=project_id)
    proposal = Proposal.objects.select_for_update().select_related("freelancer").get(pk=proposal_id)
    return project, proposal


def _lock_interview(interview_id):
    proposal_id = Interview.objects.values_list("proposal_id", flat=True).get(pk=interview_id)
    project, proposal = _lock(proposal_id)
    interview = Interview.objects.select_for_update().get(pk=interview_id)
    return project, proposal, interview


def _is_open(project, proposal):
    return project.status == Project.Status.OPEN and proposal.status == Proposal.Status.PENDING


def active_interview(proposal):
    return next((i for i in proposal.interviews.all() if i.is_active), None)


@transaction.atomic
def propose(proposal_id, *, slots, duration_minutes, location, note=""):
    project, proposal = _lock(proposal_id)
    if not _is_open(project, proposal) or not proposal.freelancer.is_active:
        raise InterviewError("مصاحبه فقط برای پیشنهادِ در انتظارِ یک پروژه‌ی باز است.")
    if active_interview(proposal):
        raise InterviewError("برای این پیشنهاد یک مصاحبه‌ی فعال دارید. اول آن را لغو کنید.")
    if duration_minutes not in DURATIONS:
        raise InterviewError("مدت مصاحبه نامعتبر است.")
    now = timezone.now()
    if not 1 <= len(slots) <= MAX_SLOTS or len(set(slots)) != len(slots):
        raise InterviewError("۱ تا ۳ زمان متفاوت پیشنهاد کنید.")
    if any(not now + MIN_NOTICE <= s <= now + MAX_AHEAD for s in slots):
        raise InterviewError("هر زمان باید دست‌کم یک ساعت دیگر و حداکثر ۶۰ روز دیگر باشد.")

    interview = Interview.objects.create(
        proposal=proposal, location=location.strip(), note=note.strip(),
        duration_minutes=duration_minutes,
    )
    for starts_at in sorted(slots):
        InterviewSlot.objects.create(interview=interview, starts_at=starts_at)
    notifications.on_interview_proposed(project, proposal)
    return interview


def _busy(user_ids, starts_at, minutes):
    """Does one of these people already have an interview in that period?"""
    ends_at = starts_at + timedelta(minutes=minutes)
    near = Interview.objects.filter(
        Q(proposal__freelancer_id__in=user_ids) | Q(proposal__project__employer_id__in=user_ids),
        status=Interview.Status.SCHEDULED,
        starts_at__lt=ends_at,
        starts_at__gt=starts_at - timedelta(minutes=max(DURATIONS)),
    )
    return any(other.ends_at > starts_at for other in near)


def _close(interview, status):
    interview.status = status
    interview.responded_at = timezone.now()
    interview.save(update_fields=["status", "starts_at", "responded_at"])


@transaction.atomic
def accept(interview_id, slot_id):
    """The freelancer picks one of the offered times."""
    project, proposal, interview = _lock_interview(interview_id)
    if (interview.status != Interview.Status.PROPOSED or not _is_open(project, proposal)
            or not project.employer.is_active):
        raise InterviewError("این درخواست مصاحبه دیگر معتبر نیست.")
    slot = interview.slots.filter(pk=slot_id).first()
    if slot is None or slot.starts_at <= timezone.now():
        raise InterviewError("یکی از زمان‌های آینده‌ی پیشنهادشده را انتخاب کنید.")
    people = [project.employer_id, proposal.freelancer_id]
    # makes parallel acceptances of the same person wait, so _busy stays true
    list(User.objects.select_for_update(no_key=True).filter(pk__in=people).order_by("pk"))
    if _busy(people, slot.starts_at, interview.duration_minutes):
        raise InterviewError("این زمان با یک مصاحبه‌ی دیگرِ شما یا کارفرما تداخل دارد.")
    interview.starts_at = slot.starts_at
    _close(interview, Interview.Status.SCHEDULED)
    notifications.on_interview_scheduled(project, proposal, interview)
    return interview


@transaction.atomic
def decline(interview_id):
    """The freelancer refuses all offered times."""
    project, proposal, interview = _lock_interview(interview_id)
    if interview.status != Interview.Status.PROPOSED:
        raise InterviewError("این درخواست مصاحبه دیگر در انتظار پاسخ نیست.")
    _close(interview, Interview.Status.DECLINED)
    notifications.on_interview_declined(project, proposal)
    return interview


@transaction.atomic
def cancel(interview_id, user):
    """The employer may cancel at any time; the freelancer after choosing a time."""
    project, proposal, interview = _lock_interview(interview_id)
    by_employer = user.pk == project.employer_id
    if not interview.is_active or (
            not by_employer and interview.status != Interview.Status.SCHEDULED):
        raise InterviewError("این مصاحبه را نمی‌توان لغو کرد.")
    _close(interview, Interview.Status.CANCELLED)
    other = proposal.freelancer_id if by_employer else project.employer_id
    notifications.on_interview_cancelled(project, other)
    return interview
