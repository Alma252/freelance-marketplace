"""Figures and charts of the dashboard, always computed from the live tables."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts.models import User
from projects.models import Category, Project
from proposals.models import Contract, Proposal
from reports.models import Report

WEEKS = 12


def ordinary_users():
    return User.objects.filter(admin_record__isnull=True)


def totals():
    P = Project.Status
    return {
        "users": ordinary_users().aggregate(
            total=Count("pk"),
            active=Count("pk", filter=Q(status=User.STATUS_ACTIVE)),
            blocked=Count("pk", filter=Q(status=User.STATUS_BLOCKED)),
        ),
        "projects": Project.objects.aggregate(
            total=Count("pk"),
            open=Count("pk", filter=Q(status=P.OPEN)),
            completed=Count("pk", filter=Q(status=P.COMPLETED)),
        ),
        "proposals": Proposal.objects.aggregate(
            total=Count("pk"),
            pending=Count("pk", filter=Q(status=Proposal.Status.PENDING)),
        ),
        "contracts": Contract.objects.aggregate(
            total=Count("pk"),
            running=Count("pk", filter=~Q(project__status__in=(P.COMPLETED, P.CANCELLED))),
        ),
        "open_reports": Report.objects.filter(status=Report.Status.OPEN).count(),
    }


def _with_percent(rows):
    """Adds the size of each bar, relative to the largest one."""
    top = max((r["value"] for r in rows), default=0) or 1
    return [{**r, "percent": round(100 * r["value"] / top)} for r in rows]


def weekly(queryset, field, today=None):
    """New rows per week (Saturday to Friday) for the last WEEKS weeks, oldest first."""
    today = today or timezone.localdate()
    this_saturday = today - timedelta(days=(today.weekday() + 2) % 7)
    first = this_saturday - timedelta(weeks=WEEKS - 1)
    counts = [0] * WEEKS
    per_day = (
        queryset.annotate(day=TruncDate(field))
        .filter(day__gte=first, day__lte=today)
        .values("day").annotate(n=Count("pk")).order_by("day")
    )
    for row in per_day:
        counts[(row["day"] - first).days // 7] += row["n"]
    return _with_percent(
        [{"start": first + timedelta(weeks=i), "value": n} for i, n in enumerate(counts)]
    )


def weekly_charts():
    charts = (
        ("کاربران جدید", ordinary_users(), "created_at"),
        ("پروژه‌های جدید", Project.objects.all(), "created_at"),
        ("پیشنهادهای جدید", Proposal.objects.all(), "created_at"),
        ("قراردادهای جدید", Contract.objects.all(), "signed_at"),
    )
    result = []
    for title, queryset, field in charts:
        bars = weekly(queryset, field)
        result.append({"title": title, "bars": bars, "total": sum(b["value"] for b in bars)})
    return result


def by_status(model):
    counts = dict(
        model.objects.values_list("status").annotate(n=Count("pk")).order_by("status")
    )
    return _with_percent(
        [{"label": label, "value": counts.get(key, 0)} for key, label in model.Status.choices]
    )


def top_categories(limit=6):
    categories = (
        Category.objects.annotate(n=Count("projects")).filter(n__gt=0).order_by("-n", "title")
    )
    return _with_percent([{"label": c.title, "value": c.n} for c in categories[:limit]])
