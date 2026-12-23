from django.contrib import messages
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.access import admin_required
from accounts.ratelimit import rate_limit
from proposals.models import Contract
from workspace.access import workspace_access_required
from workspace.models import Delivery
from workspace.views import file_response

from . import services
from .models import Dispute


def _run(request, action, success):
    try:
        action()
    except services.DisputeError as e:
        messages.error(request, str(e))
        return False
    except DatabaseError:
        messages.error(request, "عملیات ناموفق بود. دوباره تلاش کنید.")
        return False
    messages.success(request, success)
    return True


# --------------------------------------------------------------- the two parties
@require_POST
@workspace_access_required()
@rate_limit("dispute", 5, 600, key_func=lambda r: str(r.user.pk))
def dispute_open(request, project_id):
    _run(
        request,
        lambda: services.open_dispute(project_id, request.user, request.POST.get("reason", "")),
        "اختلاف ثبت شد. تا رأی مدیر، وضعیت پروژه تغییر نمی‌کند.",
    )
    return redirect("workspace:detail", project_id=project_id)


@require_POST
@workspace_access_required()
def dispute_withdraw(request, project_id):
    _run(
        request,
        lambda: services.withdraw_dispute(project_id, request.user),
        "اختلاف پس گرفته شد.",
    )
    return redirect("workspace:detail", project_id=project_id)


# ----------------------------------------------------------------------- admin
def _dispute(pk):
    return get_object_or_404(
        Dispute.objects.select_related("project__employer", "opened_by", "resolved_by"), pk=pk
    )


@admin_required
def admin_list(request):
    status = request.GET.get("status", Dispute.Status.OPEN)
    disputes = Dispute.objects.select_related("project", "opened_by")
    if status in Dispute.Status.values:
        disputes = disputes.filter(status=status)
    else:
        status = "all"
    return render(
        request,
        "panel/disputes.html",
        {
            "page": Paginator(disputes, 20).get_page(request.GET.get("page")),
            "status": status,
            "tabs": [*Dispute.Status.choices, ("all", "همه")],
            "querystring": f"status={status}",
        },
    )


@admin_required
def admin_detail(request, pk):
    """Evidence for the ruling: contract and deliveries. Private chats stay private."""
    dispute = _dispute(pk)
    contract = Contract.objects.select_related("offer__proposal__freelancer", "escrow").filter(
        project=dispute.project
    ).first()
    return render(
        request,
        "panel/dispute_detail.html",
        {
            "dispute": dispute,
            "project": dispute.project,
            "contract": contract,
            "escrow": getattr(contract, "escrow", None),
            "deliveries": Delivery.objects.filter(project=dispute.project)
            .select_related("revision_request"),
            "outcomes": Dispute.Outcome.choices,
        },
    )


@admin_required
@require_POST
def admin_resolve(request, pk):
    _dispute(pk)
    done = _run(
        request,
        lambda: services.resolve_dispute(
            pk, request.user, request.POST.get("outcome", ""), request.POST.get("note", "")
        ),
        "رأی ثبت شد و به دو طرف اطلاع داده شد.",
    )
    return redirect("panel:disputes") if done else redirect("panel:dispute", pk=pk)


@admin_required
def admin_file(request, pk, delivery_id):
    """Delivered files of a disputed project, for the admin who has to judge them."""
    dispute = _dispute(pk)
    return file_response(get_object_or_404(Delivery, pk=delivery_id, project=dispute.project))
