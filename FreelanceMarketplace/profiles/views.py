from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from projects.models import Category, Project
from proposals.invitations import invite_note, invitable_freelancer_ids, invitable_projects
from proposals.models import Invitation
from reviews.services import received_reviews
from workspace.storage import private_storage

from .forms import FreelancerSearchForm, ProfileForm
from .items import KINDS
from .models import PortfolioItem, Profile
from .search import SORTS, featured_freelancer, freelancer_skills, search
from .services import (
    completed_projects,
    completion,
    delete_image,
    job_stats,
    profile_rating,
    save_image,
    save_item,
    sections_for,
)


def _forbid_admin(user):
    if is_admin(user):
        raise PermissionDenied("مدیر پروفایل ندارد.")


def _kind_or_404(key):
    try:
        return KINDS[key]
    except KeyError:
        raise Http404


def _editor_url(anchor=""):
    return reverse("profiles:me") + (f"#{anchor}" if anchor else "")


def _ensure_profile(user):
    """Profile rows are created lazily; items need one to belong to."""
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


# ------------------------------------------------------------------- editor
@login_required
def profile_view(request):
    user = request.user
    _forbid_admin(user)
    profile = Profile.objects.filter(user=user).first()

    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            old_avatar = profile.avatar_path if profile else None
            new_avatar = save_image(user.pk, "avatar", d["avatar"]) if d.get("avatar") else None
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
                    profile.hourly_rate = d["hourly_rate"]
                    profile.availability = d["availability"]
                    if new_avatar:
                        profile.avatar_path = new_avatar
                    profile.save()
                    profile.skills.set(d["skills"])
            except DatabaseError:
                delete_image(new_avatar)
                messages.error(request, "ذخیره‌ی پروفایل ناموفق بود. دوباره تلاش کنید.")
            else:
                if new_avatar:
                    delete_image(old_avatar)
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
                "hourly_rate": profile.hourly_rate if profile else None,
                "availability": profile.availability if profile else Profile.Availability.AVAILABLE,
                "skills": profile.skills.all() if profile else [],
            }
        )

    sections = sections_for(profile)
    return render(
        request,
        "profiles/profile.html",
        {
            "form": form,
            "profile": profile,
            "sections": sections,
            "can_add": {k: len(sections[k]) < KINDS[k].limit for k in sections},
            "limits": {k: KINDS[k].limit for k in KINDS},
            "completion": completion(profile, sections),
            "rating": profile_rating(user),
            "stats": job_stats(user),
        },
    )


@login_required
@require_POST
def avatar_remove(request):
    _forbid_admin(request.user)
    profile = Profile.objects.filter(user=request.user).first()
    if profile and profile.avatar_path:
        old = profile.avatar_path
        try:
            profile.avatar_path = None
            profile.save(update_fields=["avatar_path"])
        except DatabaseError:
            messages.error(request, "حذف عکس ناموفق بود. دوباره تلاش کنید.")
        else:
            delete_image(old)
            messages.success(request, "عکس پروفایل حذف شد.")
    return redirect("profiles:me")


# ------------------------------------------- portfolio / work / education / certificates
@login_required
def item_create(request, kind):
    k = _kind_or_404(kind)
    _forbid_admin(request.user)
    profile = _ensure_profile(request.user)
    if k.model.objects.filter(profile=profile).count() >= k.limit:
        messages.error(request, f"حداکثر {k.limit} مورد از «{k.singular}» می‌توانید ثبت کنید.")
        return redirect(_editor_url(k.key))

    if request.method == "POST":
        form = k.form(request.POST, request.FILES)
        if form.is_valid():
            try:
                save_item(k, profile, form)
            except DatabaseError:
                messages.error(request, "ذخیره ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(request, f"«{k.singular}» ذخیره شد.")
                return redirect(_editor_url(k.key))
    else:
        form = k.form()
    return render(request, "profiles/item_form.html", {"form": form, "kind": k, "obj": None})


@login_required
def item_edit(request, kind, pk):
    k = _kind_or_404(kind)
    _forbid_admin(request.user)
    obj = get_object_or_404(k.model.objects.select_related("profile"), pk=pk, profile__user=request.user)

    if request.method == "POST":
        form = k.form(request.POST, request.FILES, instance=obj)
        if form.is_valid():
            try:
                save_item(k, obj.profile, form, instance=obj)
            except DatabaseError:
                messages.error(request, "ذخیره ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(request, f"«{k.singular}» به‌روزرسانی شد.")
                return redirect(_editor_url(k.key))
    else:
        form = k.form(instance=obj)
    return render(request, "profiles/item_form.html", {"form": form, "kind": k, "obj": obj})


@login_required
@require_POST
def item_delete(request, kind, pk):
    k = _kind_or_404(kind)
    _forbid_admin(request.user)
    obj = get_object_or_404(k.model, pk=pk, profile__user=request.user)
    image_path = getattr(obj, "image_path", None)
    try:
        obj.delete()
    except DatabaseError:
        messages.error(request, "حذف ناموفق بود. دوباره تلاش کنید.")
    else:
        delete_image(image_path)
        messages.success(request, f"«{k.singular}» حذف شد.")
    return redirect(_editor_url(k.key))


# --------------------------------------------------------------- freelancers
@login_required
def freelancer_list(request):
    form = FreelancerSearchForm(request.GET)
    form.is_valid()
    d = form.cleaned_data
    chosen = list(d.get("skills") or [])
    category = Category.objects.filter(pk=d.get("category")).first() if d.get("category") else None
    params = {
        "q": d.get("q", ""),
        "category": category.pk if category else None,
        "availability": d.get("availability", ""),
        "max_rate": d.get("max_rate"),
        "sort": d.get("sort") or "rating",
    }
    # the featured card only makes sense on the plain first page, not inside search results
    plain = not (params["q"] or chosen or category or params["availability"]
                 or params["max_rate"] is not None or request.GET.get("page"))
    featured = featured_freelancer() if plain else None
    found = search(skill_ids=[s.pk for s in chosen], **params)
    querystring = request.GET.copy()
    querystring.pop("page", None)
    without_category = querystring.copy()
    without_category.pop("category", None)
    page = Paginator(found, 12).get_page(request.GET.get("page"))
    shown = list(page.object_list)
    if featured is not None:
        shown.append(featured)
    invite_ids = set()
    if not is_admin(request.user):
        invite_ids = invitable_freelancer_ids(request.user, [p.user_id for p in shown])
    for profile in shown:
        profile.can_invite = (
            profile.user_id in invite_ids
            and profile.availability != Profile.Availability.UNAVAILABLE
        )
    return render(
        request,
        "profiles/freelancer_list.html",
        {
            "page": page,
            "skills": freelancer_skills(),
            "categories": Category.objects.all(),
            "category": category,
            "featured": featured,
            "chosen_ids": {s.pk for s in chosen},
            "availabilities": Profile.Availability.choices,
            "sorts": [(key, value[0]) for key, value in SORTS.items()],
            "querystring": querystring.urlencode(),
            "without_category": without_category.urlencode(),
            **params,
        },
    )


# ------------------------------------------------------------ public profile
@login_required
def profile_public(request, user_id):
    """Read-only profile: only the information a user chose to publish."""
    target = get_object_or_404(get_user_model(), pk=user_id)
    if is_admin(target) or not target.is_active:
        raise Http404
    profile = Profile.objects.filter(user=target).first()
    page = Paginator(received_reviews(target), 10).get_page(request.GET.get("page"))
    invitable = list(invitable_projects(request.user, target)) if target != request.user else []
    sent = list(
        Invitation.objects.filter(project__employer=request.user, freelancer=target).select_related("project")
    ) if target != request.user else []
    return render(
        request,
        "profiles/public_profile.html",
        {
            "target": target,
            "profile": profile,
            "skills": list(profile.skills.all()) if profile else [],
            "sections": sections_for(profile),
            "rating": profile_rating(target),
            "stats": job_stats(target),
            "completed": completed_projects(target),
            "page": page,
            "is_me": target.pk == request.user.pk,
            "invitable": invitable,
            "sent_invitations": sent,
            "invite_note": invite_note(request.user, target, invitable, sent)
            if target != request.user and not is_admin(request.user) else "",
        },
    )


# ------------------------------------------------- images (login required)
def _serve_image(path):
    try:
        fh = private_storage.open(path, "rb")
    except (FileNotFoundError, SuspiciousFileOperation, ValueError):
        raise Http404
    response = FileResponse(fh, content_type="image/jpeg")  # always re-encoded as JPEG
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=86400"
    return response


@login_required
def avatar_image(request, user_id):
    profile = get_object_or_404(Profile, user_id=user_id)
    if not profile.avatar_path:
        raise Http404
    return _serve_image(profile.avatar_path)


@login_required
def portfolio_image(request, item_id):
    item = get_object_or_404(PortfolioItem, pk=item_id)
    if not item.image_path:
        raise Http404
    return _serve_image(item.image_path)