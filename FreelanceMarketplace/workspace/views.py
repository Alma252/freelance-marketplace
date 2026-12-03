from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from accounts.ratelimit import rate_limit
from projects.lifecycle import (
    DELIVERABLE_STATUSES,
    EMPLOYER,
    FREELANCER,
    MESSAGING_STATUSES,
    LifecycleError,
    allowed_targets,
    transition_project,
)
from projects.models import Project

from .access import workspace_access_required
from .deliveries import DeliveryError, approve_delivery, request_revision, submit_delivery
from .forms import (
    ALLOWED_DELIVERY_EXTENSIONS,
    DeliveryForm,
    MessageForm,
    RevisionForm,
    max_delivery_file_size,
)
from .models import Delivery, Message, RevisionRequest
from .services import mark_read, party_projects, unread_by_project
from .storage import private_storage
from reviews.services import review_context

MESSAGES_PER_PAGE = 50


@workspace_access_required()
def workspace_detail(request, project_id):
    ws = request.workspace
    user = request.user
    project = ws.project
    targets = allowed_targets(project.status, ws.role)

    # conversation: newest page first; older pages via ?page=N
    paginator = Paginator(
        Message.objects.filter(project=project).select_related("sender"),
        MESSAGES_PER_PAGE,
    )
    page = paginator.get_page(request.GET.get("page") or paginator.num_pages)
    chat_messages = list(page.object_list)

    # messages from the other party that this page view makes "read"
    new_ids = {m.pk for m in chat_messages if m.sender_id != user.pk and m.read_at is None}
    if new_ids:
        mark_read(new_ids)

    # deliveries (newest version first) with their revision request, if any
    deliveries = list(
        Delivery.objects.filter(project=project).select_related("revision_request")
    )
    pending_delivery = next(
        (d for d in deliveries if d.status == Delivery.Status.PENDING_REVIEW), None
    )

    return render(
        request,
        "workspace/workspace.html",
        {
            "ws": ws,
            "project": project,
            "employer": ws.employer,
            "freelancer": ws.freelancer,
            "proposal": ws.proposal,
            "can_cancel": Project.Status.CANCELLED in targets,
            "chat_messages": chat_messages,
            "page": page,
            "new_ids": new_ids,
            "can_message": project.status in MESSAGING_STATUSES,
            "message_form": MessageForm(),
            "deliveries": deliveries,
            "pending_delivery": pending_delivery,
            "can_deliver": ws.role == FREELANCER and project.status in DELIVERABLE_STATUSES,
            "can_review": (
                ws.role == EMPLOYER
                and project.status == Project.Status.SUBMITTED
                and pending_delivery is not None
            ),
            "revision_form": RevisionForm(),
            **review_context(project, user),
        },
    )


@require_POST
@workspace_access_required(roles={EMPLOYER})
def workspace_cancel(request, project_id):
    try:
        transition_project(project_id, Project.Status.CANCELLED, EMPLOYER)
    except LifecycleError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "لغو پروژه ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "پروژه لغو شد.")
    return redirect("workspace:detail", project_id=project_id)


# ------------------------------------------------------------------ messages
@require_POST
@workspace_access_required()
@rate_limit("message", 30, 60, key_func=lambda r: str(r.user.pk))
def message_send(request, project_id):
    back = reverse("workspace:detail", args=[project_id]) + "#messages"
    form = MessageForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["body"][0])
        return redirect(back)
    try:
        with transaction.atomic():
            project = Project.objects.select_for_update().get(pk=project_id)
            if project.status not in MESSAGING_STATUSES:
                messages.error(request, "در این وضعیت پروژه امکان ارسال پیام وجود ندارد.")
                return redirect(back)
            Message.objects.create(
                project=project,
                sender=request.user,
                body=form.cleaned_data["body"],
            )
    except DatabaseError:
        messages.error(request, "ارسال پیام ناموفق بود. دوباره تلاش کنید.")
    return redirect(back)


# ---------------------------------------------------------------- deliveries
@workspace_access_required(roles={FREELANCER})
def delivery_submit(request, project_id):
    ws = request.workspace
    if ws.project.status not in DELIVERABLE_STATUSES:
        messages.error(request, "در این وضعیت پروژه امکان تحویل کار وجود ندارد.")
        return redirect("workspace:detail", project_id=project_id)

    if request.method == "POST":
        form = DeliveryForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            try:
                submit_delivery(
                    project_id,
                    request.user,
                    title=d["title"],
                    description=d["description"],
                    result_url=d["result_url"],
                    uploaded=d["file"],
                )
            except (DeliveryError, LifecycleError) as e:
                messages.error(request, str(e))
                return redirect("workspace:detail", project_id=project_id)
            except DatabaseError:
                messages.error(request, "ثبت تحویل ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(request, "کار شما تحویل داده شد.")
                return redirect("workspace:detail", project_id=project_id)
    else:
        form = DeliveryForm()

    last_revision = None
    if ws.project.status == Project.Status.REQUESTED_REVISION:
        last_revision = (
            RevisionRequest.objects.filter(delivery__project_id=project_id)
            .order_by("-created_at")
            .first()
        )
    return render(
        request,
        "workspace/delivery_form.html",
        {
            "form": form,
            "project": ws.project,
            "last_revision": last_revision,
            "allowed_extensions": ALLOWED_DELIVERY_EXTENSIONS,
            "max_mb": max_delivery_file_size() // (1024 * 1024),
        },
    )


@require_POST
@workspace_access_required(roles={EMPLOYER})
def delivery_approve(request, project_id, delivery_id):
    get_object_or_404(Delivery, pk=delivery_id, project_id=project_id)
    try:
        approve_delivery(project_id, delivery_id)
    except (DeliveryError, LifecycleError) as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "تأیید نهایی ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "نتیجه‌ی کار تأیید شد و پروژه تکمیل شد.")
    return redirect("workspace:detail", project_id=project_id)


@require_POST
@workspace_access_required(roles={EMPLOYER})
def delivery_revision(request, project_id, delivery_id):
    get_object_or_404(Delivery, pk=delivery_id, project_id=project_id)
    form = RevisionForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["description"][0])
        return redirect("workspace:detail", project_id=project_id)
    try:
        request_revision(project_id, delivery_id, request.user, form.cleaned_data["description"])
    except (DeliveryError, LifecycleError) as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "ثبت درخواست اصلاح ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "درخواست اصلاح ثبت شد.")
    return redirect("workspace:detail", project_id=project_id)


@workspace_access_required()
def delivery_download(request, project_id, delivery_id):
    """Only the two participants get here (decorator); files have no public URL."""
    delivery = get_object_or_404(Delivery, pk=delivery_id, project_id=project_id)
    if not delivery.file_path:
        raise Http404
    try:
        fh = private_storage.open(delivery.file_path, "rb")
    except (FileNotFoundError, SuspiciousFileOperation, ValueError):
        raise Http404
    response = FileResponse(fh, as_attachment=True, filename=delivery.file_name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ------------------------------------------------------------- my workspaces
@login_required
def workspace_list(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر فضای کاری ندارد.")
    projects = list(
        party_projects(request.user).select_related("employer").order_by("-updated_at")
    )
    unread = unread_by_project(request.user)
    for p in projects:
        p.unread = unread.get(p.pk, 0)
        p.is_employer = p.employer_id == request.user.pk
    return render(request, "workspace/workspace_list.html", {"projects": projects})