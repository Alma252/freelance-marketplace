from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.db import DatabaseError
from django.http import FileResponse, Http404
from django.utils import timezone
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from accounts.ratelimit import rate_limit
from projects.lifecycle import (
    DELIVERABLE_STATUSES,
    EMPLOYER,
    FREELANCER,
    LifecycleError,
    MESSAGING_STATUSES,
    allowed_targets,
    transition_project,
)
from disputes.models import Dispute
from projects.models import Project

from .access import workspace_access_required
from .conversations import (
    MessagingError,
    can_write,
    chat_context,
    conversation_proposal,
    get_conversation,
    send_message,
)
from .deliveries import DeliveryError, approve_delivery, request_revision, submit_delivery
from .forms import (
    ALLOWED_DELIVERY_EXTENSIONS,
    DeliveryForm,
    MessageForm,
    RevisionForm,
    max_delivery_file_size,
)
from .models import Conversation, Delivery, RevisionRequest
from .services import party_projects, unread_by_project, user_conversations
from .storage import private_storage
from proposals.models import Contract, Offer, Proposal
from reviews.services import review_context
from wallet import services as wallet
from wallet.models import Escrow


def _workspace_conversation(ws):
    conversation, _ = Conversation.objects.get_or_create(
        project=ws.project, freelancer=ws.freelancer
    )
    return conversation


@workspace_access_required()
def workspace_detail(request, project_id):
    ws = request.workspace
    user = request.user
    project = ws.project
    targets = allowed_targets(project.status, ws.role)

    # the same conversation the two parties had before the contract
    conversation = _workspace_conversation(ws)
    contract = Contract.objects.select_related("offer").filter(project=project).first()

    # deliveries (newest version first) with their revision request, if any
    deliveries = list(
        Delivery.objects.filter(project=project).select_related("revision_request")
    )
    pending_delivery = next(
        (d for d in deliveries if d.status == Delivery.Status.PENDING_REVIEW), None
    )

    milestones = list(contract.offer.milestones.all()) if contract else []
    current_milestone = next((m for m in milestones if not m.paid_at), None)

    disputes = list(Dispute.objects.filter(project=project).select_related("opened_by"))
    dispute = next((d for d in disputes if d.status == Dispute.Status.OPEN), None)

    return render(
        request,
        "workspace/workspace.html",
        {
            "ws": ws,
            "project": project,
            "employer": ws.employer,
            "freelancer": ws.freelancer,
            "proposal": ws.proposal,
            "can_cancel": (
                Project.Status.CANCELLED in targets
                and not dispute
                and not wallet.cancel_blocked(project)
            ),
            "escrow": Escrow.objects.filter(contract__project=project).first(),
            "contract": contract,
            **chat_context(conversation, user, request.GET.get("page")),
            "chat_with": ws.other_party,
            "can_message": can_write(project, ws.proposal),
            "send_url": reverse("workspace:message_send", args=[project.pk]),
            "deliveries": deliveries,
            "pending_delivery": pending_delivery,
            "dispute": dispute,
            "milestones": milestones,
            "current_milestone": current_milestone if project.status in MESSAGING_STATUSES else None,
            "is_last_milestone": bool(milestones) and current_milestone == milestones[-1],
            "ruling": next((d for d in disputes if d.status == Dispute.Status.RESOLVED), None),
            "can_dispute": project.status in MESSAGING_STATUSES,
            "can_deliver": (
                not dispute
                and ws.role == FREELANCER
                and project.status in DELIVERABLE_STATUSES
            ),
            "can_review": (
                not dispute
                and ws.role == EMPLOYER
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
def _send(request, conversation):
    form = MessageForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["body"][0])
        return
    try:
        send_message(conversation, request.user, form.cleaned_data["body"])
    except MessagingError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "ارسال پیام ناموفق بود. دوباره تلاش کنید.")


message_rate_limit = rate_limit("message", 30, 60, key_func=lambda r: str(r.user.pk))


@require_POST
@workspace_access_required()
@message_rate_limit
def message_send(request, project_id):
    _send(request, _workspace_conversation(request.workspace))
    return redirect(reverse("workspace:detail", args=[project_id]) + "#messages")


@login_required
def conversation_list(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر به گفتگوهای خصوصی دسترسی ندارد.")
    conversations = list(user_conversations(request.user))
    labels = dict(Proposal.Status.choices)
    for c in conversations:
        c.is_employer = c.project.employer_id == request.user.pk
        c.other_party = c.freelancer if c.is_employer else c.project.employer
        c.proposal_label = labels.get(c.proposal_status, "")
    return render(
        request, "workspace/conversation_list.html", {"conversations": conversations}
    )


@login_required
def conversation_detail(request, pk):
    conversation = get_conversation(request.user, pk)
    project = conversation.project
    proposal = conversation_proposal(conversation)
    is_employer = project.employer_id == request.user.pk
    return render(
        request,
        "workspace/conversation.html",
        {
            "conversation": conversation,
            "project": project,
            "proposal": proposal,
            "is_employer": is_employer,
            **chat_context(conversation, request.user, request.GET.get("page")),
            "chat_with": conversation.freelancer if is_employer else project.employer,
            "can_message": can_write(project, proposal),
            "send_url": reverse("workspace:conversation_send", args=[conversation.pk]),
            "pending_offer": Offer.objects.filter(
                proposal=proposal, status=Offer.Status.PENDING
            ).first(),
            "can_decide": (
                project.status == Project.Status.OPEN
                and proposal.status == Proposal.Status.PENDING
            ),
            "has_workspace": proposal.status == Proposal.Status.ACCEPTED,
        },
    )


@require_POST
@login_required
@message_rate_limit
def conversation_send(request, pk):
    _send(request, get_conversation(request.user, pk))
    return redirect("workspace:conversation", pk=pk)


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
        completed = approve_delivery(project_id, delivery_id)
    except (DeliveryError, LifecycleError) as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "تأیید نهایی ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(
            request,
            "نتیجه‌ی کار تأیید شد و پروژه تکمیل شد." if completed
            else "مرحله تأیید و مبلغ آن پرداخت شد. پروژه برای مرحله‌ی بعد ادامه دارد.",
        )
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
    return file_response(
        get_object_or_404(Delivery, pk=delivery_id, project_id=project_id)
    )


def file_response(delivery):
    """The delivered file as a download. The caller has already checked access."""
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
ACTIVE = (
    Project.Status.IN_PROGRESS, Project.Status.SUBMITTED, Project.Status.REQUESTED_REVISION,
)


@login_required
def workspace_list(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر فضای کاری ندارد.")
    accepted = Proposal.objects.filter(status=Proposal.Status.ACCEPTED).select_related(
        "freelancer", "freelancer__profile"
    )
    projects = list(
        party_projects(request.user)
        .select_related("employer", "employer__profile", "contract__offer")
        .prefetch_related(Prefetch("proposals", queryset=accepted, to_attr="accepted"))
        .order_by("-updated_at")
    )
    unread = unread_by_project(request.user)
    today = timezone.localdate()
    for p in projects:
        p.unread = unread.get(p.pk, 0)
        p.is_employer = p.employer_id == request.user.pk
        p.partner = p.accepted[0].freelancer if p.is_employer else p.employer
        contract = getattr(p, "contract", None)  # always there after the migration, guarded anyway
        p.contract_amount = contract.offer.amount if contract else None
        # whose turn it is: the freelancer works, the employer reviews a delivery
        if p.status in (Project.Status.IN_PROGRESS, Project.Status.REQUESTED_REVISION):
            p.my_turn = not p.is_employer
        elif p.status == Project.Status.SUBMITTED:
            p.my_turn = p.is_employer
        else:
            p.my_turn = False
        p.due_date = contract.due_date if contract else None
        p.days_left = (p.due_date - today).days if p.due_date else None
    counts = {
        "all": len(projects),
        "active": sum(p.status in ACTIVE for p in projects),
        "turn": sum(p.my_turn for p in projects),
        "done": sum(p.status == Project.Status.COMPLETED for p in projects),
        "unread": sum(p.unread for p in projects),
    }
    return render(request, "workspace/workspace_list.html", {"projects": projects, "counts": counts})


# -------------------------------------------------------------------- escrow
@require_POST
@workspace_access_required(roles={FREELANCER})
def escrow_give_back(request, project_id):
    try:
        wallet.give_back(project_id, request.user.pk)
    except wallet.WalletError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "بازگرداندن مبلغ ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "مبلغ امانت به کارفرما برگشت.")
    return redirect("workspace:detail", project_id=project_id)
