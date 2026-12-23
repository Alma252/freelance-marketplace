from django.db import transaction
from django.db.models import Avg, Count

from notifications import services as notifications
from projects.models import Project

from .forms import ReviewForm
from .models import Review


class ReviewError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def submit_review(project_id, reviewer, reviewee, rating, comment):
    """
    One party reviews the other. The project row is locked so that two parallel
    requests cannot both pass the "already reviewed" check; the database enforces
    the same rules (completed project, the two parties, one review each).
    """
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project_id)
        if project.status != Project.Status.COMPLETED:
            raise ReviewError("فقط پس از تکمیل پروژه می‌توانید امتیاز و نظر ثبت کنید.")
        if Review.objects.filter(project=project, reviewer=reviewer).exists():
            raise ReviewError("شما قبلاً برای این پروژه نظر ثبت کرده‌اید.")
        review = Review.objects.create(
            project=project,
            reviewer=reviewer,
            reviewee=reviewee,
            rating=rating,
            comment=comment,
        )
        notifications.on_review(project, review)
        return review


def rating_summary(user):
    """{'average': Decimal|None, 'count': int} over all reviews `user` received."""
    return Review.objects.filter(reviewee=user).aggregate(
        average=Avg("rating"), count=Count("id")
    )


def received_reviews(user):
    return Review.objects.filter(reviewee=user).select_related("reviewer", "project")


def review_context(project, user):
    """Template context for the reviews section of a project's workspace page."""
    reviews = list(Review.objects.filter(project=project).select_related("reviewer"))
    my_review = next((r for r in reviews if r.reviewer_id == user.pk), None)
    return {
        "project_reviews": reviews,
        "my_review": my_review,
        "can_rate": project.status == Project.Status.COMPLETED and my_review is None,
        "review_form": ReviewForm(),
    }
