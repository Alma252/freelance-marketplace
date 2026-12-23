"""What the project page tells a visitor beyond the project itself. Everything is computed from real data."""
from django.db.models import Avg, Count, Exists, Max, Min, OuterRef, Q
from django.utils import timezone

from profiles.models import Profile

from .models import Project, SavedProject

# position of each status on the way from proposal to payment
STAGES = {
    Project.Status.OPEN: 0,
    Project.Status.IN_PROGRESS: 1,
    Project.Status.SUBMITTED: 2,
    Project.Status.REQUESTED_REVISION: 2,
    Project.Status.COMPLETED: 4,  # every step is done
}
MIN_COMPARABLE = 2  # fewer other projects say nothing about the usual budget


def days_left(project):
    """Days until the deadline (negative when it has passed), or None."""
    if project.deadline is None:
        return None
    return (project.deadline - timezone.localdate()).days


def budget_position(project):
    """Where the budget stands among open projects of the same category and payment type."""
    others = Project.objects.public().filter(
        pricing_type=project.pricing_type,
        pk__in=Project.categories.through.objects.filter(
            category__in=project.categories.all()
        ).values("project"),
    ).exclude(pk=project.pk)
    found = others.aggregate(
        count=Count("pk"), low=Min("budget"), high=Max("budget"), average=Avg("budget")
    )
    if found["count"] < MIN_COMPARABLE:
        return None
    low, high = min(found["low"], project.budget), max(found["high"], project.budget)
    ratio = project.budget / found["average"]
    return {
        "low": low,
        "high": high,
        "percent": round((project.budget - low) / (high - low) * 100) if high > low else 50,
        "label": "بالاتر از" if ratio > 1.15 else "پایین‌تر از" if ratio < 0.85 else "نزدیک به",
        "count": found["count"],
    }


def skill_match(project, user):
    """Which of the needed skills are in the profile of this user; None if there is nothing to compare."""
    needed = {s.pk for s in project.skills.all()}
    profile = Profile.objects.filter(user=user).first()
    own = set(profile.skills.values_list("pk", flat=True)) if profile else set()
    if not needed or not own:
        return None
    matched = needed & own
    return {
        "ids": matched,
        "count": len(matched),
        "total": len(needed),
        "percent": round(len(matched) / len(needed) * 100),
    }


def similar_projects(project, user, limit=3):
    """Other public projects with a common skill or category, the most common skills first."""
    skills, categories = list(project.skills.all()), list(project.categories.all())
    return (
        Project.objects.public()
        .exclude(pk=project.pk)
        .exclude(employer=user)
        .filter(Q(skills__in=skills) | Q(categories__in=categories))
        .select_related("employer")
        .prefetch_related("categories", "skills")
        .annotate(
            common_skills=Count("skills", filter=Q(skills__in=skills), distinct=True),
            is_saved=Exists(SavedProject.objects.filter(user=user, project=OuterRef("pk"))),
        )
        .order_by("-common_skills", "-created_at")[:limit]
    )
