"""Search for freelancers: free text, skills, availability, hourly rate."""
from django.db.models import Avg, Count, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from accounts.models import User
from projects.models import Project, Skill
from proposals.models import Proposal
from reviews.models import Review

from .models import Profile

SORTS = {
    "rating": ("بیشترین امتیاز", (F("rating").desc(nulls_last=True), "-completed")),
    "completed": ("بیشترین پروژه‌ی تکمیل‌شده", ("-completed", F("rating").desc(nulls_last=True))),
    "rate": ("کمترین نرخ ساعتی", (F("hourly_rate").asc(nulls_last=True),)),
    "newest": ("جدیدترین", ()),
}


def _per_user(queryset, user_field, aggregate):
    """One aggregated value per profile. A subquery, so that joins do not multiply rows."""
    return Subquery(
        queryset.filter(**{user_field: OuterRef("user_id")})
        .order_by().values(user_field).annotate(result=aggregate).values("result")
    )


def category_skills(category_id):
    """
    Skills that belong to a category: asked for by its projects, and by fewer projects
    of the other categories. A skill like Python, asked for everywhere, says nothing
    about the category.
    """
    skills = Skill.objects.annotate(
        inside=Count("projects", filter=Q(projects__categories=category_id), distinct=True),
        outside=Count("projects", filter=~Q(projects__categories=category_id), distinct=True),
    ).filter(inside__gt=0)
    return [s.pk for s in skills if s.inside >= s.outside]


def freelancers():
    """
    Public profiles with something to show: active accounts (never admins, who have no
    profile) that filled in a title or at least one skill.
    """
    completed = Proposal.objects.filter(
        status=Proposal.Status.ACCEPTED, project__status=Project.Status.COMPLETED
    )
    has_skill = Profile.skills.through.objects.values("profile_id")
    return (
        Profile.objects.filter(user__status=User.STATUS_ACTIVE)
        .filter(Q(professional_title__gt="") | Q(pk__in=has_skill))
        .annotate(
            rating=_per_user(Review.objects.all(), "reviewee", Avg("rating")),
            review_count=Coalesce(_per_user(Review.objects.all(), "reviewee", Count("pk")), 0),
            completed=Coalesce(_per_user(completed, "freelancer", Count("pk")), 0),
        )
        .select_related("user")
        .prefetch_related("skills")
    )


def search(*, q="", skill_ids=(), category=None, availability="", max_rate=None, sort="rating"):
    found = freelancers()
    if category:
        # "graphic designers": people who have a skill that projects of this category need
        found = found.filter(skills__in=category_skills(category))
    for word in q.split():
        found = found.filter(
            Q(user__first_name__icontains=word) | Q(user__last_name__icontains=word)
            | Q(professional_title__icontains=word) | Q(bio__icontains=word)
        )
    for skill_id in skill_ids:  # one filter() per skill: ALL of them are required
        found = found.filter(skills__id=skill_id)
    if availability in Profile.Availability.values:
        found = found.filter(availability=availability)
    if max_rate is not None:
        found = found.filter(hourly_rate__lte=max_rate)
    return found.distinct().order_by(*SORTS[sort][1], "-created_at", "-pk")


def freelancer_skills():
    """Skills that at least one listed freelancer has, with how many have it."""
    return (
        Skill.objects.filter(profiles__in=freelancers())
        .annotate(people=Count("profiles", distinct=True))
        .order_by("-people", "name")
    )


def featured_freelancer():
    """The best rated freelancer who has at least one review; ties go to more completed projects."""
    return freelancers().filter(review_count__gte=1).order_by(
        F("rating").desc(nulls_last=True), "-completed", "-pk"
    ).first()
