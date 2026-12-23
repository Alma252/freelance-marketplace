import uuid

from django.db import transaction

from projects.models import Project
from proposals.models import Proposal
from reviews.services import rating_summary
from workspace.storage import private_storage


# ------------------------------------------------------------------- images
def save_image(user_id, kind, content):
    """Store a processed image under a random name in the private storage."""
    return private_storage.save(f"profiles/{user_id}/{kind}-{uuid.uuid4().hex}.jpg", content)


def delete_image(path):
    if path:
        try:
            private_storage.delete(path)
        except OSError:
            pass


def save_item(kind, profile, form, instance=None):
    """
    Save a valid ModelForm of any profile item kind for `profile`. For items with an
    image the new file is stored first and removed again if the database part fails;
    the old file is removed only after the new data is saved.
    """
    old_path = instance.image_path if (kind.has_image and instance) else None
    image = form.cleaned_data.get("image") if kind.has_image else None
    remove_image = bool(kind.has_image and form.cleaned_data.get("remove_image"))
    new_path = save_image(profile.user_id, "portfolio", image) if image else None
    try:
        with transaction.atomic():
            obj = form.save(commit=False)
            obj.profile = profile
            if kind.has_image:
                if new_path:
                    obj.image_path = new_path
                elif remove_image:
                    obj.image_path = None
            obj.save()
    except Exception:
        delete_image(new_path)
        raise
    if new_path or remove_image:
        delete_image(old_path)
    return obj


# --------------------------------------------------------------- page data
def sections_for(profile):
    """All profile sections; empty lists while the user has no profile yet."""
    if profile is None:
        return {"portfolio": [], "work": [], "education": [], "certificate": []}
    return {
        "portfolio": list(profile.portfolio_items.all()),
        "work": list(profile.work_experiences.all()),
        "education": list(profile.educations.all()),
        "certificate": list(profile.certificates.all()),
    }


def job_stats(user):
    """Completed projects, computed from the projects themselves (never stored)."""
    return {
        "as_freelancer": Proposal.objects.filter(
            freelancer=user,
            status=Proposal.Status.ACCEPTED,
            project__status=Project.Status.COMPLETED,
        ).count(),
        "as_employer": Project.objects.filter(
            employer=user, status=Project.Status.COMPLETED
        ).count(),
    }


def completed_projects(user, limit=6):
    """The latest projects this user finished as a freelancer."""
    return Project.objects.filter(
        status=Project.Status.COMPLETED,
        proposals__freelancer=user,
        proposals__status=Proposal.Status.ACCEPTED,
    ).prefetch_related("skills").order_by("-updated_at")[:limit]


def profile_rating(user):
    s = rating_summary(user)
    avg = float(s["average"]) if s["average"] is not None else None
    return {
        "average": round(avg, 1) if avg is not None else None,
        "rounded": int(avg + 0.5) if avg is not None else 0,
        "count": s["count"],
    }


def completion(profile, sections):
    """Profile completeness (percent + checklist), shown on the profile editor."""
    bio = (profile.bio or "").strip() if profile else ""
    steps = [
        ("عکس پروفایل", bool(profile and profile.avatar_path)),
        ("عنوان حرفه‌ای", bool(profile and profile.professional_title)),
        ("معرفی کوتاه (حداقل ۵۰ کاراکتر)", len(bio) >= 50),
        ("شهر / مکان", bool(profile and profile.location)),
        ("حداقل ۳ مهارت", bool(profile and profile.skills.count() >= 3)),
        ("نرخ ساعتی", bool(profile and profile.hourly_rate)),
        ("حداقل یک نمونه‌کار", bool(sections["portfolio"])),
        ("یک سابقه‌ی کاری یا تحصیلی", bool(sections["work"] or sections["education"])),
        ("حداقل یک گواهی‌نامه", bool(sections["certificate"])),
    ]
    done = sum(1 for _, ok in steps if ok)
    return {"percent": round(done * 100 / len(steps)), "steps": steps}