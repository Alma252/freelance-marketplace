"""Real numbers for the front page of visitors and of members."""
from django.db.models import Avg, Count, Q

from accounts.models import User
from reviews.models import Review

from .models import Project, Skill


def front_numbers():
    rating = Review.objects.aggregate(average=Avg("rating"))["average"]
    return {
        "projects": Project.objects.exclude(status=Project.Status.DRAFT).count(),
        "users": User.objects.filter(status="active").count(),
        "rating": round(rating, 1) if rating is not None else None,
    }


def wanted_skills(limit=12):
    """Skills that open projects ask for, the most wanted first."""
    is_open = Q(projects__status=Project.Status.OPEN, projects__employer__status="active")
    return (
        Skill.objects.annotate(open_projects=Count("projects", filter=is_open, distinct=True))
        .filter(open_projects__gt=0)
        .order_by("-open_projects", "name")[:limit]
    )
