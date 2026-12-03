from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from accounts.models import is_admin
from reviews.services import rating_summary, received_reviews

from .forms import ProfileForm
from .models import Profile


@login_required
def profile_view(request):
    user = request.user
    if is_admin(user):
        raise PermissionDenied("مدیر پروفایل ندارد.")

    profile = Profile.objects.filter(user=user).first()

    if request.method == "POST":
        form = ProfileForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            try:
                with transaction.atomic():
                    user.first_name = d["first_name"]
                    user.last_name = d["last_name"]
                    user.save(update_fields=["first_name", "last_name"])

                    if profile is None:
                        profile = Profile(user=user)
                    profile.professional_title = d["professional_title"] or None
                    profile.bio = d["bio"] or None
                    profile.location = d["location"] or None
                    profile.save()
                    profile.skills.set(d["skills"])
            except DatabaseError:
                messages.error(request, "ذخیره‌ی پروفایل ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(request, "پروفایل با موفقیت ذخیره شد.")
                return redirect("profiles:me")
    else:
        form = ProfileForm(
            initial={
                "first_name": user.first_name,
                "last_name": user.last_name,
                "professional_title": profile.professional_title if profile else "",
                "bio": profile.bio if profile else "",
                "location": profile.location if profile else "",
                "skills": profile.skills.all() if profile else [],
            }
        )
    return render(
        request,
        "profiles/profile.html",
        {"form": form, "rating": rating_summary(user)},
    )


@login_required
def profile_public(request, user_id):
    """Read-only profile of a user: details, average rating and received reviews."""
    target = get_object_or_404(get_user_model(), pk=user_id)
    if is_admin(target):
        raise Http404
    profile = Profile.objects.filter(user=target).first()
    page = Paginator(received_reviews(target), 10).get_page(request.GET.get("page"))
    return render(
        request,
        "profiles/public_profile.html",
        {
            "target": target,
            "profile": profile,
            "skills": list(profile.skills.all()) if profile else [],
            "rating": rating_summary(target),
            "page": page,
        },
    )