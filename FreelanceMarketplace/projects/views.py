from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .models import Category, Project
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from django.shortcuts import redirect

from accounts.models import is_admin
from .forms import ProjectForm
from django.db.models import Count
from django.views.decorators.http import require_POST
from proposals.models import Proposal


@login_required
def project_list(request):
    q = (request.GET.get("q") or "").strip()
    category_id = request.GET.get("category") or ""

    projects = (
        Project.objects.filter(status=Project.Status.OPEN)
        .select_related("employer")
        .prefetch_related("categories", "skills")
    )
    if q:
        projects = projects.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if category_id.isdigit():
        projects = projects.filter(categories__id=int(category_id))
    projects = projects.distinct()

    page = Paginator(projects, 10).get_page(request.GET.get("page"))

    # برای حفظ فیلترها در لینک‌های صفحه‌بندی
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "projects/project_list.html",
        {
            "page": page,
            "categories": Category.objects.all(),
            "q": q,
            "selected_category": int(category_id) if category_id.isdigit() else None,
            "querystring": params.urlencode(),
        },
    )


@login_required
def project_detail(request, pk):
    project = get_object_or_404(
        Project.objects.select_related("employer").prefetch_related("categories", "skills"),
        pk=pk,
    )
    is_owner = project.employer_id == request.user.pk
    has_proposal = Proposal.objects.filter(
        project=project, freelancer=request.user
    ).exists()
    if project.status != Project.Status.OPEN and not is_owner and not has_proposal:
        raise Http404
    existing = None
    if not is_owner and not is_admin(request.user):
        existing = Proposal.objects.filter(project=project, freelancer=request.user).first()
    return render(
        request,
        "projects/project_detail.html",
        {
            "project": project,
            "is_owner": is_owner,
            "existing_proposal": existing,
            "user_is_admin": is_admin(request.user),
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
        form = ProjectForm()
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
            )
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
    if project.status != Project.Status.DRAFT:
        messages.error(request, "فقط پیش‌نویس قابل انتشار است.")
        return redirect("projects:mine")
    try:
        project.status = Project.Status.OPEN
        project.save(update_fields=["status"])
    except DatabaseError:
        messages.error(request, "انتشار پروژه ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "پروژه منتشر شد.")
    return redirect("projects:mine")