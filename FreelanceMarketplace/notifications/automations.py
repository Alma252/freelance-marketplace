"""
Automation workflows. `manage.py run_automations` runs them once, or in a loop.

  1. send_pending_emails : e-mails for the queued notifications, with retries
  2. remind_deadlines    : reminds both sides before a contract is due
  3. send_weekly_report  : last week's activity, for every active admin
  4. remind_interviews   : reminds both sides a day before an interview
  5. index_projects      : vectors of new or changed projects, for semantic search

Running them more often than needed is harmless: UNIQUE(user_id, dedupe_key) makes
sure that a reminder or a report is created only once, also with parallel workers.
"""
import logging
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import Admin, User
from assistant.client import AIError
from interviews.models import Interview
from projects import semantic
from projects.models import Project
from proposals.models import Contract, Proposal

from .models import Notification

logger = logging.getLogger(__name__)

MAX_EMAIL_ATTEMPTS = 5
REMINDER_DAYS = (1, 3)  # days before the due date, nearest first
# the freelancer still has to deliver something in these statuses
WAITING_FOR_WORK = (Project.Status.IN_PROGRESS, Project.Status.REQUESTED_REVISION)


# -------------------------------------------------------------------- 1. mail
def _deliver(notification):
    lines = [f"سلام {notification.user.first_name}،", "", notification.title]
    if notification.body:
        lines += ["", notification.body]
    if notification.url:
        lines += ["", f"مشاهده: {settings.SITE_URL}{notification.url}"]
    send_mail(
        subject=" ".join(notification.title.split()),  # a subject has no line breaks
        message="\n".join(lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[notification.user.email],
    )


def send_pending_emails(limit=100):
    """Returns the number of sent e-mails. One bad address does not stop the rest."""
    Status = Notification.EmailStatus
    ids = list(
        Notification.objects.filter(
            email_status=Status.PENDING, user__status=User.STATUS_ACTIVE
        ).order_by("id").values_list("pk", flat=True)[:limit]
    )
    sent = 0
    for pk in ids:
        with transaction.atomic():
            # skip_locked: another worker is already sending this one
            n = (
                Notification.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("user")
                .filter(pk=pk, email_status=Status.PENDING)
                .first()
            )
            if n is None:
                continue
            n.email_attempts += 1
            try:
                _deliver(n)
            except Exception:
                logger.exception("E-mail of notification %s failed", pk)
                if n.email_attempts >= MAX_EMAIL_ATTEMPTS:
                    n.email_status = Status.FAILED
            else:
                n.email_status = Status.SENT
                n.emailed_at = timezone.now()
                sent += 1
            n.save(update_fields=["email_attempts", "email_status", "emailed_at"])
    return sent


def _create_once(rows):
    """Insert notifications; the ones that already exist are skipped. Returns the new count."""
    keys = [(r.user_id, r.dedupe_key) for r in rows]
    known = set(
        Notification.objects.filter(dedupe_key__in={k for _, k in keys})
        .values_list("user_id", "dedupe_key")
    )
    new = [r for r, key in zip(rows, keys) if key not in known]
    Notification.objects.bulk_create(new, ignore_conflicts=True)
    return len(new)


# --------------------------------------------------------------- 2. deadlines
def remind_deadlines(today=None):
    today = today or timezone.localdate()
    contracts = Contract.objects.filter(
        project__status__in=WAITING_FOR_WORK,
        due_date__gte=today,
        due_date__lte=today + timedelta(days=max(REMINDER_DAYS)),
    ).select_related("project", "offer__proposal")

    rows = []
    for contract in contracts:
        left = (contract.due_date - today).days
        step = next(d for d in REMINDER_DAYS if left <= d)
        when = "امروز" if left == 0 else f"{left} روز دیگر"
        for user_id in (contract.project.employer_id, contract.offer.proposal.freelancer_id):
            rows.append(
                Notification(
                    user_id=user_id,
                    kind=Notification.Kind.DEADLINE,
                    title=f"مهلت تحویل نزدیک است: {contract.project.title}"[:200],
                    body=f"سررسید قرارداد: {when} ({contract.due_date:%Y/%m/%d}).",
                    url=reverse("workspace:detail", args=[contract.project_id]),
                    dedupe_key=f"deadline:{contract.pk}:{step}",
                    email_status=Notification.EmailStatus.PENDING,
                )
            )
    return _create_once(rows)


def remind_interviews(now=None):
    now = now or timezone.now()
    interviews = Interview.objects.filter(
        status=Interview.Status.SCHEDULED,
        starts_at__gt=now,
        starts_at__lte=now + timedelta(days=1),
    ).select_related("proposal__project")

    rows = []
    for interview in interviews:
        project = interview.proposal.project
        when = timezone.localtime(interview.starts_at)
        for user_id in (project.employer_id, interview.proposal.freelancer_id):
            rows.append(
                Notification(
                    user_id=user_id,
                    kind=Notification.Kind.INTERVIEW,
                    title=f"یادآوری مصاحبه: {project.title}"[:200],
                    body=f"{when:%Y/%m/%d} ساعت {when:%H:%M}، روش گفتگو: {interview.location}",
                    url=reverse("interviews:list"),
                    dedupe_key=f"interview:{interview.pk}",
                    email_status=Notification.EmailStatus.PENDING,
                )
            )
    return _create_once(rows)


# ------------------------------------------------------------------ 3. report
def weekly_figures(start, end):
    """Activity in [start, end) (aware datetimes)."""
    period = {"created_at__gte": start, "created_at__lt": end}
    return {
        "کاربر جدید": User.objects.filter(**period).count(),
        "پروژه‌ی جدید": Project.objects.filter(**period).count(),
        "پیشنهاد جدید": Proposal.objects.filter(**period).count(),
        "قرارداد جدید": Contract.objects.filter(
            signed_at__gte=start, signed_at__lt=end
        ).count(),
    }


def last_full_week(today):
    """The last finished week, Saturday to Friday: (first day, day after the last)."""
    this_saturday = today - timedelta(days=(today.weekday() + 2) % 7)
    return this_saturday - timedelta(days=7), this_saturday


def send_weekly_report(today=None):
    first, after = last_full_week(today or timezone.localdate())
    admins = list(
        Admin.objects.filter(user__status=User.STATUS_ACTIVE).values_list("user_id", flat=True)
    )
    if not admins:
        return 0
    figures = weekly_figures(
        *(timezone.make_aware(datetime.combine(day, time.min)) for day in (first, after))
    )
    body = "\n".join(f"{label}: {value}" for label, value in figures.items())
    last = after - timedelta(days=1)
    return _create_once(
        [
            Notification(
                user_id=user_id,
                kind=Notification.Kind.REPORT,
                title=f"گزارش هفتگی {first:%Y/%m/%d} تا {last:%Y/%m/%d}",
                body=body,
                url=reverse("panel:dashboard"),
                dedupe_key=f"weekly:{first:%Y-%m-%d}",
                email_status=Notification.EmailStatus.PENDING,
            )
            for user_id in admins
        ]
    )


def index_projects(limit=100):
    if not semantic.enabled():
        return 0
    try:
        return semantic.index(Project.objects.public(), limit)
    except AIError:  # the client has logged it; the next run tries again
        return 0


def run_all():
    """Reminders and reports first, so that their e-mails leave in the same run."""
    result = {}
    for name, job in (
        ("reminders", remind_deadlines),
        ("interviews", remind_interviews),
        ("reports", send_weekly_report),
        ("emails", send_pending_emails),
        ("search_index", index_projects),
    ):
        try:
            result[name] = job()
        except Exception:  # one broken workflow must not stop the others
            logger.exception("Automation %s failed", name)
            result[name] = None
    return result
