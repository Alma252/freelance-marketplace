from disputes.models import Dispute
from reports.models import Report

from .models import is_admin


def role(request):
    # no `user` when a request is refused before the authentication middleware (error 400)
    if not is_admin(getattr(request, "user", None)):
        return {"user_is_admin": False}
    return {
        "user_is_admin": True,
        "open_report_count": Report.objects.filter(status=Report.Status.OPEN).count(),
        "open_dispute_count": Dispute.objects.filter(status=Dispute.Status.OPEN).count(),
    }
