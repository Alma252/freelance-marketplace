"""
Violation reports. The views decide who may see the target; the rules about WHEN a
report may be filed or closed are here and, again, in the trigger `reports_validate`.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import is_admin
from notifications import services as notifications
from projects.models import Project

from .models import Report


class ReportError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def file_report(reporter, *, reason, description, target_user=None, project=None):
    if is_admin(reporter):
        raise ReportError("مدیر گزارش تخلف ثبت نمی‌کند.")
    if target_user is not None and (target_user.pk == reporter.pk or is_admin(target_user)):
        raise ReportError("این کاربر قابل گزارش نیست.")
    if project is not None and (
        project.employer_id == reporter.pk or project.status == Project.Status.DRAFT
    ):
        raise ReportError("این پروژه قابل گزارش نیست.")

    target = {"target_user": target_user, "project": project}
    already = "گزارش قبلی شما درباره‌ی همین مورد هنوز در حال بررسی است."
    if Report.objects.filter(reporter=reporter, status=Report.Status.OPEN, **target).exists():
        raise ReportError(already)
    try:
        with transaction.atomic():
            report = Report.objects.create(
                reporter=reporter, reason=reason, description=description, **target
            )
            notifications.on_report_filed(report)
    except IntegrityError as e:  # two identical requests at the same moment
        raise ReportError(already) from e
    return report


@transaction.atomic
def close_report(report_id, admin, status, note=""):
    """An admin accepts (resolved) or rejects (dismissed) a report; this is final."""
    if status not in (Report.Status.RESOLVED, Report.Status.DISMISSED):
        raise ReportError("نتیجه‌ی گزارش نامعتبر است.")
    report = Report.objects.select_for_update().get(pk=report_id)
    if report.status != Report.Status.OPEN:
        raise ReportError("این گزارش قبلاً بررسی شده است.")
    report.status = status
    report.admin_note = note
    report.handled_by = admin
    report.handled_at = timezone.now()
    report.save(update_fields=["status", "admin_note", "handled_by", "handled_at"])
    notifications.on_report_closed(report)
    return report
