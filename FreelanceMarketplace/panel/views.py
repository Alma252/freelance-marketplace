"""
The admin panel. Every view is wrapped by `admin_required`, so access is decided in
the backend; hiding the menu from other users is only cosmetic.
"""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.access import admin_required
from accounts.models import User, is_admin
from accounts.services import AccountError, set_user_status
from projects.lifecycle import ADMIN, LifecycleError, transition_project
from projects.models import Project
from proposals.models import Contract, Proposal
from reports.models import Report
from reports.services import ReportError, close_report

from . import stats
from .catalog import KINDS, CatalogError, delete_item, save_item


def _page(request, queryset, size=20):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def _querystring(request):
    """The current filters without the page number, for the pagination links."""
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


@admin_required
def dashboard(request):
    return render(
        request,
        "panel/dashboard.html",
        {
            "totals": stats.totals(),
            "weekly": stats.weekly_charts(),
            "weeks": stats.WEEKS,
            "breakdowns": [
                {"title": "پروژه‌ها بر اساس وضعیت", "rows": stats.by_status(Project)},
                {"title": "پیشنهادها بر اساس وضعیت", "rows": stats.by_status(Proposal)},
                {"title": "پرکاربردترین دسته‌بندی‌ها", "rows": stats.top_categories()},
            ],
        },
    )


# --------------------------------------------------------------------- users
@admin_required
def user_list(request):
    q = (request.GET.get("q") or "").strip()
    status = request.GET.get("status") or ""
    users = User.objects.select_related("profile", "admin_record").order_by("-created_at", "-id")
    for word in q.split():  # "sara karimi" finds first name + last name
        users = users.filter(
            Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(email__icontains=word)
        )
    if status in dict(User.STATUS_CHOICES):
        users = users.filter(status=status)
    else:
        status = ""
    return render(
        request,
        "panel/users.html",
        {
            "page": _page(request, users), "q": q, "status": status,
            "statuses": User.STATUS_CHOICES, "querystring": _querystring(request),
        },
    )


@admin_required
def user_detail(request, pk):
    target = get_object_or_404(User.objects.select_related("profile"), pk=pk)
    return render(
        request,
        "panel/user_detail.html",
        {
            "target": target,
            "target_is_admin": is_admin(target),
            "actions": [s for s in User.STATUS_CHOICES if s[0] != target.status],
            "figures": {
                "پروژه‌های ثبت‌شده": target.projects.count(),
                "پیشنهادهای ارسالی": Proposal.objects.filter(freelancer=target).count(),
                "قراردادها": Contract.objects.filter(
                    Q(project__employer=target) | Q(offer__proposal__freelancer=target)
                ).count(),
            },
            "projects": target.projects.exclude(status=Project.Status.DRAFT)[:10],
            "reports": Report.objects.filter(
                Q(target_user=target) | Q(project__employer=target)
            ).select_related("target_user", "project")[:10],
            "history": target.status_changes.select_related("admin")[:20],
        },
    )


@admin_required
@require_POST
def user_set_status(request, pk):
    get_object_or_404(User, pk=pk)
    try:
        user = set_user_status(
            pk, request.user, request.POST.get("status"), request.POST.get("reason", "")
        )
    except AccountError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"وضعیت حساب به «{user.get_status_display()}» تغییر کرد.")
    return redirect("panel:user", pk=pk)


# ---------------------------------------------------- categories and skills
def _kind(key):
    if key not in KINDS:
        raise Http404
    return KINDS[key]


@admin_required
def catalog(request, kind):
    kind = _kind(kind)
    q = (request.GET.get("q") or "").strip()
    items = kind.with_usage()
    if q:
        items = items.filter(**{f"{kind.field}__icontains": q})
    return render(
        request,
        "panel/catalog.html",
        {
            "kind": kind, "kinds": KINDS.values(), "q": q,
            "page": _page(request, items, 30), "querystring": _querystring(request),
        },
    )


@admin_required
@require_POST
def catalog_save(request, kind, pk=None):
    """Creates an item, or renames the one with this pk."""
    kind = _kind(kind)
    item = get_object_or_404(kind.model, pk=pk) if pk else None
    try:
        save_item(kind, request.POST.get("name"), item)
    except CatalogError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "تغییر نام ذخیره شد." if pk else f"{kind.singular} اضافه شد.")
    return redirect("panel:catalog", kind=kind.key)


@admin_required
@require_POST
def catalog_delete(request, kind, pk):
    kind = _kind(kind)
    get_object_or_404(kind.model, pk=pk)
    try:
        delete_item(kind, pk)
    except CatalogError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"{kind.singular} حذف شد.")
    return redirect("panel:catalog", kind=kind.key)


# ------------------------------------------------------------------- reports
@admin_required
def report_list(request):
    status = request.GET.get("status", Report.Status.OPEN)
    reports = Report.objects.select_related("reporter", "target_user", "project__employer")
    if status in Report.Status.values:
        reports = reports.filter(status=status)
    else:
        status = "all"
    return render(
        request,
        "panel/reports.html",
        {
            "page": _page(request, reports), "status": status,
            "tabs": [*Report.Status.choices, ("all", "همه")],
            "querystring": _querystring(request),
        },
    )


@admin_required
def report_detail(request, pk):
    report = get_object_or_404(
        Report.objects.select_related("reporter", "target_user", "project__employer", "handled_by"),
        pk=pk,
    )
    same_target = Report.objects.filter(
        target_user=report.target_user, project=report.project
    ).exclude(pk=pk)
    return render(
        request,
        "panel/report_detail.html",
        {
            "report": report,
            "is_open": report.status == Report.Status.OPEN,
            "can_cancel_project": report.project and report.project.status == Project.Status.OPEN,
            "same_target_count": same_target.count(),
        },
    )


@admin_required
@require_POST
def report_close(request, pk):
    get_object_or_404(Report, pk=pk)
    try:
        close_report(
            pk, request.user, request.POST.get("status"), request.POST.get("note", "").strip()
        )
    except ReportError as e:
        messages.error(request, str(e))
        return redirect("panel:report", pk=pk)
    messages.success(request, "نتیجه‌ی گزارش ثبت شد و به گزارش‌دهنده اطلاع داده شد.")
    return redirect("panel:reports")


@admin_required
@require_POST
def report_cancel_project(request, pk):
    """Takes the reported project down (only while it is open)."""
    report = get_object_or_404(Report, pk=pk, project__isnull=False)
    try:
        transition_project(report.project_id, Project.Status.CANCELLED, ADMIN)
    except LifecycleError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "پروژه لغو شد و به کارفرما و فریلنسرها اطلاع داده شد.")
    return redirect("panel:report", pk=pk)
