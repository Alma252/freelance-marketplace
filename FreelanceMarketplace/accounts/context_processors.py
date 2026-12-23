from reports.models import Report

from .models import is_admin


def role(request):
    if not is_admin(request.user):
        return {"user_is_admin": False}
    return {
        "user_is_admin": True,
        "open_report_count": Report.objects.filter(status=Report.Status.OPEN).count(),
    }
