from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from decimal import Decimal, InvalidOperation

from accounts.models import is_admin
from assistant.client import AIError
from assistant.services import project_initial
from profiles.models import Profile
from profiles.services import job_stats, profile_rating
from proposals.models import Invitation, Proposal
from reviews.services import received_reviews

from . import insights, semantic
from .access import get_visible_project
from .forms import ProjectForm
from .lifecycle import EMPLOYER, LifecycleError, transition_project
from .market import front_numbers, wanted_skills
from .models import Category, Project, SavedProject

PAGE_SIZE = 9  # three rows of three cards

SORTS = {
    "newest": "-created_at",
    "oldest": "created_at",
    "budget_desc": "-budget",
    "budget_asc": "budget",
}


def _parse_money(value):
    """تبدیل امن ورودی بودجه به Decimal؛ مقدار نامعتبر را None برمی‌گرداند."""
    try:
        amount = Decimal(str(value or "").strip())
    except (InvalidOperation, ValueError, TypeError):
        return None

    if not amount.is_finite() or amount < 0:
        return None

    return amount


def _filtered_projects(request, text_search=True):
    q = (request.GET.get("q") or "").strip()[:200]
    category_id = (request.GET.get("category") or "").strip()
    pricing = (request.GET.get("pricing") or "").strip()
    sort = (request.GET.get("sort") or "newest").strip()

    if sort not in SORTS:
        sort = "newest"

    budget_min_value = request.GET.get("budget_min", "")
    budget_max_value = request.GET.get("budget_max", "")
    budget_min = _parse_money(budget_min_value)
    budget_max = _parse_money(budget_max_value)

    projects = (
        Project.objects.public()
        .select_related("employer")
        .prefetch_related("categories", "skills")
    )

    if q and text_search:
        projects = projects.filter(
            Q(title__icontains=q) | Q(description__icontains=q) | Q(skills__name__icontains=q)
        )

    if category_id.isdigit():
        projects = projects.filter(categories__id=int(category_id))
    else:
        category_id = ""

    if pricing in (Project.PricingType.FIXED, Project.PricingType.HOURLY):
        projects = projects.filter(pricing_type=pricing)
    else:
        pricing = ""

    if budget_min is not None:
        projects = projects.filter(budget__gte=budget_min)

    if budget_max is not None:
        projects = projects.filter(budget__lte=budget_max)

    projects = projects.distinct().order_by(SORTS[sort], "-id")

    filters = {
        "q": q,
        "selected_category": int(category_id) if category_id else None,
        "pricing": pricing,
        "sort": sort,
        "budget_min": str(budget_min) if budget_min is not None else "",
        "budget_max": str(budget_max) if budget_max is not None else "",
    }

    return projects, filters


@login_required
def project_list(request):
    use_meaning = (
        semantic.enabled()
        and request.GET.get("mode") == "semantic"
        and bool(request.GET.get("q", "").strip())
    )
    projects, filters = _filtered_projects(request, text_search=not use_meaning)

    ranked, notice = None, ""
    if use_meaning:
        try:
            ranked = semantic.search(filters["q"], projects, request.user.pk)
        except AIError as e:
            notice = f"{e} نتیجه‌ی جست‌وجوی متنی را می‌بینید."
            projects, filters = _filtered_projects(request)

    projects = projects.annotate(
        is_saved=Exists(SavedProject.objects.filter(user=request.user, project=OuterRef("pk")))
    )
    if ranked is None:
        page = Paginator(projects, PAGE_SIZE).get_page(request.GET.get("page"))
    else:  # keep the order of the ranking
        page = Paginator(ranked, PAGE_SIZE).get_page(request.GET.get("page"))
        found = {p.pk: p for p in projects.filter(pk__in=page.object_list)}
        page.object_list = [found[pk] for pk in page.object_list if pk in found]

    # حفظ تمام فیلترها در لینک‌های صفحه‌بندی
    params = request.GET.copy()
    params.pop("page", None)

    categories = list(Category.objects.all())

    def url_without(*keys):
        """Link that removes one active filter and keeps the rest."""
        cleaned = request.GET.copy()
        for key in keys:
            cleaned.pop(key, None)
        cleaned.pop("page", None)
        query = cleaned.urlencode()
        return reverse("projects:list") + (f"?{query}" if query else "")

    active_filters = []
    if filters["q"]:
        active_filters.append({"label": f"جست‌وجو: {filters['q']}", "url": url_without("q")})
    if filters["selected_category"]:
        category = next(
            (c for c in categories if c.id == filters["selected_category"]), None
        )
        if category:
            active_filters.append({"label": category.title, "url": url_without("category")})
    if filters["pricing"]:
        label = dict(Project.PricingType.choices).get(filters["pricing"], filters["pricing"])
        active_filters.append({"label": label, "url": url_without("pricing")})
    if filters["budget_min"]:
        active_filters.append({"label": f"از {filters['budget_min']} تومان", "url": url_without("budget_min")})
    if filters["budget_max"]:
        active_filters.append({"label": f"تا {filters['budget_max']} تومان", "url": url_without("budget_max")})

    context = {
        "page": page,
        "total": page.paginator.count,
        "categories": categories,
        "active_filters": active_filters,
        "querystring": params.urlencode(),
        "semantic_enabled": semantic.enabled(),
        "semantic_mode": request.GET.get("mode") == "semantic",
        "by_meaning": ranked is not None,
        "notice": notice,
        **filters,
    }

    # درخواست Live Search فقط HTML بخش نتایج را دریافت می‌کند.
    if request.headers.get("X-Requested-With") == "fetch":
        return render(request, "projects/_project_results.html", context)

    context |= {"numbers": front_numbers(), "wanted_skills": wanted_skills()}
    return render(request, "projects/project_list.html", context)


@login_required
def project_suggest(request):
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse({"suggestions": []})
    titles = (
        Project.objects.public().filter(title__icontains=q)
        .order_by("-created_at")
        .values_list("title", flat=True)[:8]
    )
    return JsonResponse({"suggestions": list(titles)})


@login_required
def project_detail(request, pk):
    project = get_visible_project(request.user, pk)
    is_owner = project.employer_id == request.user.pk
    user_is_admin = is_admin(request.user)
    is_visitor = not is_owner and not user_is_admin  # could work on the project
    existing = None
    if is_visitor:
        existing = Proposal.objects.filter(project=project, freelancer=request.user).first()

    # the workspace exists once a proposal is accepted; only its two parties may open it
    accepted_freelancer_id = (
        Proposal.objects.filter(project=project, status=Proposal.Status.ACCEPTED)
        .values_list("freelancer_id", flat=True)
        .first()
    )
    can_open_workspace = accepted_freelancer_id is not None and (
        is_owner or accepted_freelancer_id == request.user.pk
    )
    return render(
        request,
        "projects/project_detail.html",
        {
            "project": project,
            "is_owner": is_owner,
            "existing_proposal": existing,
            "user_is_admin": user_is_admin,
            "is_visitor": is_visitor,
            "can_apply": is_visitor and project.is_public and existing is None,
            "can_open_workspace": can_open_workspace,
            "employer_profile": Profile.objects.filter(user=project.employer).first(),
            "employer_rating": profile_rating(project.employer),
            "employer_stats": job_stats(project.employer),
            "employer_reviews": received_reviews(project.employer)[:2],
            "proposal_count": project.proposals.exclude(status=Proposal.Status.WITHDRAWN).count(),
            "days_left": insights.days_left(project),
            "stage": insights.STAGES.get(project.status),
            "budget_position": insights.budget_position(project),
            "match": insights.skill_match(project, request.user) if is_visitor else None,
            "similar": insights.similar_projects(project, request.user),
            "invitation": Invitation.objects.filter(
                project=project, freelancer=request.user
            ).first(),
            "is_saved": SavedProject.objects.filter(user=request.user, project=project).exists(),
        },
    )


EDITABLE_STATUSES = (Project.Status.DRAFT, Project.Status.OPEN)


def _save_project(form, user, project=None, publish=False):
    data = form.cleaned_data
    with transaction.atomic():
        if project is None:
            project = Project(employer=user)
        project.title = data["title"]
        project.description = data["description"]
        project.pricing_type = data["pricing_type"]
        project.budget = data["budget"]
        project.deadline = data["deadline"]
        if publish:
            project.status = Project.Status.OPEN
        elif project.pk is None:
            project.status = Project.Status.DRAFT
        project.save()
        project.categories.set(data["categories"])
        project.skills.set(data["skills"])
    return project


@login_required
def project_create(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر اجازه‌ی ثبت پروژه ندارد.")

    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            publish = request.POST.get("action") == "publish"
            try:
                project = _save_project(form, request.user, publish=publish)
            except DatabaseError:
                messages.error(request, "ذخیره‌ی پروژه ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(
                    request,
                    "پروژه منتشر شد." if publish else "پروژه به‌عنوان پیش‌نویس ذخیره شد.",
                )
                return redirect("projects:detail", pk=project.pk)
    else:
        # ?ai=<id>: start from a draft of the AI assistant
        form = ProjectForm(initial=project_initial(request.user, request.GET.get("ai")))
    return render(request, "projects/project_form.html", {"form": form, "project": None})


@login_required
def project_edit(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer_id != request.user.pk:
        raise Http404
    if project.status not in EDITABLE_STATUSES:
        messages.error(request, "پروژه در این وضعیت قابل ویرایش نیست.")
        return redirect("projects:detail", pk=project.pk)

    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            publish = request.POST.get("action") == "publish"
            try:
                _save_project(form, request.user, project=project, publish=publish)
            except DatabaseError:
                messages.error(request, "ذخیره‌ی تغییرات ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(
                    request,
                    "پروژه منتشر شد." if publish and project.status == Project.Status.OPEN
                    else "تغییرات ذخیره شد.",
                )
                return redirect("projects:detail", pk=project.pk)
    else:
        form = ProjectForm(
            initial={
                "title": project.title,
                "description": project.description,
                "pricing_type": project.pricing_type,
                "budget": project.budget,
                "deadline": project.deadline,
                "categories": project.categories.all(),
                "skills": project.skills.all(),
            }
        )
    return render(request, "projects/project_form.html", {"form": form, "project": project})


@login_required
def my_projects(request):
    projects = (
        Project.objects.filter(employer=request.user)
        .annotate(
            proposal_count=Count(
                "proposals",
                filter=~Q(proposals__status="withdrawn"),
            ),
            has_workspace=Exists(
                Proposal.objects.filter(
                    project=OuterRef("pk"), status=Proposal.Status.ACCEPTED
                )
            ),
        )
        .order_by("-created_at")
    )
    return render(request, "projects/my_projects.html", {"projects": projects})


@login_required
@require_POST
def project_publish(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer_id != request.user.pk:
        raise Http404
    try:
        transition_project(project.pk, Project.Status.OPEN, EMPLOYER)
    except LifecycleError:
        messages.error(request, "فقط پیش‌نویس قابل انتشار است.")
    except DatabaseError:
        messages.error(request, "انتشار پروژه ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "پروژه منتشر شد.")
    return redirect("projects:mine")


@login_required
@require_POST
def project_cancel(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if project.employer_id != request.user.pk:
        raise Http404
    try:
        transition_project(project.pk, Project.Status.CANCELLED, EMPLOYER)
    except LifecycleError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "لغو پروژه ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "پروژه لغو شد.")
    return redirect("projects:mine")

# ------------------------------------------------------------- saved projects
@login_required
@require_POST
def project_save(request, pk):
    if is_admin(request.user):
        raise PermissionDenied("مدیر پروژه ذخیره نمی‌کند.")
    saved = request.POST.get("saved") == "1"
    if saved:
        project = get_object_or_404(
            Project.objects.public().exclude(employer=request.user), pk=pk
        )
        SavedProject.objects.get_or_create(user=request.user, project=project)
    else:
        SavedProject.objects.filter(user=request.user, project_id=pk).delete()

    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({"saved": saved})
    messages.success(request, "پروژه ذخیره شد." if saved else "پروژه از ذخیره‌ها حذف شد.")
    back = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        back, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(back)
    return redirect("projects:saved")


@login_required
def saved_list(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر پروژه ذخیره نمی‌کند.")
    items = (
        SavedProject.objects.filter(user=request.user).select_related("project__employer")
    )
    page = Paginator(items, 10).get_page(request.GET.get("page"))
    for item in page:
        # a closed project stays in the list, but only with its title
        project = item.project
        item.available = project.status == Project.Status.OPEN and project.employer.is_active
    return render(request, "projects/saved.html", {"page": page})
