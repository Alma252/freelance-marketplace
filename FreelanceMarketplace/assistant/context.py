"""
What the assistant may know. This is the ONLY module that reads platform data for the
model, always for one signed-in user and only what that user can see on the site.

The model itself has no access to the database and cannot start any action. Contact
details, names of other people, messages and other users' proposals are never sent.
"""
from django.db.models import Count, F, Q

from profiles.models import Profile
from profiles.services import completed_projects, profile_rating, sections_for
from projects.models import Project, Skill


def _cut(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def profile_facts(user):
    profile = Profile.objects.filter(user=user).first()
    if profile is None:
        return {"note": "کاربر هنوز پروفایل حرفه‌ای ندارد."}
    sections = sections_for(profile)
    return {
        "professional_title": profile.professional_title or "",
        "bio": _cut(profile.bio, 800),
        "skills": [s.name for s in profile.skills.all()],
        "work": [f"{w.position}، {w.company} ({w.period})" for w in sections["work"][:5]],
        "education": [f"{e.degree} {e.field_of_study or ''}".strip() for e in sections["education"][:3]],
        "portfolio": [_cut(f"{p.title}: {p.description or ''}", 200) for p in sections["portfolio"][:5]],
        "certificates": [c.title for c in sections["certificate"][:5]],
        "completed_projects": [p.title for p in completed_projects(user, 5)],
        "average_rating": profile_rating(user)["average"],
    }


def project_facts(project, description_limit=3000):
    return {
        "title": project.title,
        "description": _cut(project.description, description_limit),
        "categories": [c.title for c in project.categories.all()],
        "skills": [s.name for s in project.skills.all()],
        "pricing": project.get_pricing_type_display(),
        "budget_toman": int(project.budget),
        "deadline": project.deadline.isoformat() if project.deadline else None,
    }


def matching_projects(user, limit=5):
    """
    Open projects for this freelancer, best first. The ranking is ordinary SQL, so it is
    predictable: 2 points per required skill in the profile, 1 per skill that was only
    used in a completed project. Own projects and earlier proposals are left out.
    """
    in_profile = set(Skill.objects.filter(profiles__user=user).values_list("pk", flat=True))
    used_before = set(
        Skill.objects.filter(projects__in=[p.pk for p in completed_projects(user, 50)])
        .values_list("pk", flat=True)
    ) - in_profile
    projects = (
        Project.objects.public()
        .exclude(employer=user).exclude(proposals__freelancer=user)
        .annotate(
            # 0 is no real id: Django would answer an empty IN () with no rows at all
            known=Count("skills", filter=Q(skills__in=in_profile or {0}), distinct=True),
            used=Count("skills", filter=Q(skills__in=used_before or {0}), distinct=True),
        )
        .annotate(score=F("known") * 2 + F("used"))
        .filter(score__gt=0)
        .order_by("-score", "-created_at")
        .prefetch_related("skills", "categories")[:limit]
    )
    result = list(projects)
    for project in result:
        project.matched_skills = [
            s.name for s in project.skills.all() if s.pk in in_profile or s.pk in used_before
        ]
    return result
