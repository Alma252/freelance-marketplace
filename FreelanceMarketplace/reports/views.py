"""Pages of ordinary users: file a report and follow one's own reports."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.models import User, is_admin
from projects.access import get_visible_project

from . import services
from .forms import ReportForm
from .models import Report


def _report_page(request, back_url, **target):
    if is_admin(request.user):
        raise PermissionDenied("مدیر گزارش تخلف ثبت نمی‌کند.")
    form = ReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.file_report(request.user, **form.cleaned_data, **target)
        except services.ReportError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "گزارش شما ثبت شد و مدیر آن را بررسی می‌کند.")
        return redirect("reports:mine")
    label = Report(**target).target_label
    return render(
        request, "reports/form.html", {"form": form, "label": label, "back_url": back_url}
    )


@login_required
def report_user(request, user_id):
    target = get_object_or_404(User, pk=user_id, status=User.STATUS_ACTIVE)
    if target.pk == request.user.pk or is_admin(target):
        raise Http404
    return _report_page(request, reverse("profiles:public", args=[target.pk]), target_user=target)


@login_required
def report_project(request, project_id):
    project = get_visible_project(request.user, project_id)
    if project.employer_id == request.user.pk:
        raise Http404
    return _report_page(request, reverse("projects:detail", args=[project.pk]), project=project)


@login_required
def my_reports(request):
    reports = Report.objects.filter(reporter=request.user).select_related("target_user", "project")
    page = Paginator(reports, 20).get_page(request.GET.get("page"))
    return render(request, "reports/mine.html", {"page": page})
