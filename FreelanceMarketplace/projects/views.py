from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .models import Category, Project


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
    if project.status != Project.Status.OPEN and not is_owner:
        raise Http404
    return render(
        request,
        "projects/project_detail.html",
        {"project": project, "is_owner": is_owner},
    )