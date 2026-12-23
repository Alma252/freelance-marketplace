from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from assistant.services import proposal_initial
from interviews.services import active_interview
from projects.models import Project
from reviews.models import Review
from accounts.ratelimit import rate_limit
from wallet import services as wallet
from workspace.models import Conversation

from . import invitations, services
from .forms import OfferForm, ProposalForm
from .models import Invitation, Offer, Proposal
from .services import HiringError


@login_required
def proposal_submit(request, project_id):
    if is_admin(request.user):
        raise PermissionDenied("مدیر اجازه‌ی ارسال پیشنهاد ندارد.")

    project = get_object_or_404(Project.objects.public(), pk=project_id)
    if project.employer_id == request.user.pk:
        messages.error(request, "نمی‌توانید برای پروژه‌ی خودتان پیشنهاد ارسال کنید.")
        return redirect("projects:detail", pk=project.pk)
    if Proposal.objects.filter(project=project, freelancer=request.user).exists():
        messages.error(request, "قبلاً برای این پروژه پیشنهاد ثبت کرده‌اید.")
        return redirect("proposals:mine")

    if request.method == "POST":
        form = ProposalForm(request.POST, project=project)
        if form.is_valid():
            d = form.cleaned_data
            try:
                services.send_proposal(
                    project,
                    request.user,
                    amount=d["amount"],
                    cover_letter=d["cover_letter"],
                    estimated_days=d["estimated_days"],
                    estimated_hours=d.get("estimated_hours"),
                )
            except IntegrityError:
                messages.error(request, "قبلاً برای این پروژه پیشنهاد ثبت کرده‌اید.")
                return redirect("proposals:mine")
            except DatabaseError:
                messages.error(request, "ثبت پیشنهاد ناموفق بود. دوباره تلاش کنید.")
            else:
                messages.success(request, "پیشنهاد شما با موفقیت ثبت شد.")
                return redirect("proposals:mine")
    else:
        # ?ai=<id>: start from a text of the AI assistant
        initial = proposal_initial(request.user, request.GET.get("ai"), project)
        form = ProposalForm(project=project, initial=initial)
    return render(
        request, "proposals/proposal_form.html", {"form": form, "project": project}
    )


def _run(request, action, success, failure):
    """Run a hiring service and turn its outcome into a message; returns the result or None."""
    try:
        result = action()
    except HiringError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, failure)
    else:
        if success:
            messages.success(request, success)
        return result
    return None


# ----------------------------------------------------------- freelancer's side
@login_required
def my_proposals(request):
    proposals = list(
        Proposal.objects.filter(freelancer=request.user)
        .select_related("project")
        .prefetch_related(
            Prefetch(
                "offers",
                queryset=Offer.objects.filter(status=Offer.Status.PENDING),
                to_attr="pending_offers",
            ),
            "interviews",
        )
        .order_by("-created_at")
    )
    for p in proposals:
        p.interview = active_interview(p)
    return render(request, "proposals/my_proposals.html", {"proposals": proposals})


@login_required
@require_POST
def proposal_withdraw(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk, freelancer=request.user)
    _run(
        request,
        lambda: services.withdraw_proposal(proposal.pk),
        "پیشنهاد شما پس گرفته شد.",
        "انصراف ناموفق بود. دوباره تلاش کنید.",
    )
    return redirect("proposals:mine")


# ------------------------------------------------------------- employer's side
def _owned_proposal(request, pk):
    """A proposal for one of the user's OWN projects (404 for everybody else)."""
    return get_object_or_404(
        Proposal.objects.select_related("project", "freelancer"),
        pk=pk,
        project__employer=request.user,
    )


@login_required
def proposals_review(request, project_id):
    project = get_object_or_404(Project, pk=project_id, employer=request.user)
    proposals = list(
        Proposal.objects.filter(project=project)
        .select_related("freelancer__profile")
        .prefetch_related("freelancer__profile__skills", "offers", "interviews")
        .order_by("-created_at")
    )
    freelancer_ids = [p.freelancer_id for p in proposals]
    ratings = {
        row["reviewee"]: row
        for row in Review.objects.filter(reviewee__in=freelancer_ids)
        .order_by()
        .values("reviewee")
        .annotate(average=Avg("rating"), count=Count("id"))
    }
    sent_invitations = Invitation.objects.filter(project=project).select_related("freelancer")
    conversations = dict(
        Conversation.objects.filter(project=project).values_list("freelancer_id", "id")
    )
    for p in proposals:
        p.profile_obj = getattr(p.freelancer, "profile", None)
        p.skill_list = list(p.profile_obj.skills.all()) if p.profile_obj else []
        p.rating = ratings.get(p.freelancer_id)
        p.conversation_id = conversations.get(p.freelancer_id)
        p.last_offer = next(iter(p.offers.all()), None)  # newest first
        p.can_decide = (
            project.status == Project.Status.OPEN and p.status == Proposal.Status.PENDING
        )
        p.interview = active_interview(p)

    shortlist_only = request.GET.get("show") == "shortlist"
    shortlist_count = sum(1 for p in proposals if p.shortlisted_at)
    total = len(proposals)
    if shortlist_only:
        proposals = [p for p in proposals if p.shortlisted_at]
    return render(
        request,
        "proposals/proposals_review.html",
        {
            "project": project,
            "proposals": proposals,
            "total": total,
            "shortlist_only": shortlist_only,
            "shortlist_count": shortlist_count,
            "invitations": sent_invitations,
        },
    )


@login_required
@require_POST
def proposal_shortlist(request, pk):
    proposal = _owned_proposal(request, pk)
    add = request.POST.get("shortlisted") == "1"
    _run(
        request,
        lambda: services.set_shortlisted(proposal.pk, add),
        "به فهرست منتخب اضافه شد." if add else "از فهرست منتخب حذف شد.",
        "به‌روزرسانی فهرست منتخب ناموفق بود. دوباره تلاش کنید.",
    )
    return redirect("proposals:review", project_id=proposal.project_id)


@login_required
@require_POST
def proposal_reject(request, pk):
    proposal = _owned_proposal(request, pk)
    _run(
        request,
        lambda: services.reject_proposal(proposal.pk),
        "پیشنهاد رد شد.",
        "رد پیشنهاد ناموفق بود. دوباره تلاش کنید.",
    )
    return redirect("proposals:review", project_id=proposal.project_id)


@login_required
@require_POST
def conversation_start(request, pk):
    proposal = _owned_proposal(request, pk)
    conversation = _run(
        request,
        lambda: services.start_conversation(proposal.pk),
        None,
        "شروع گفتگو ناموفق بود. دوباره تلاش کنید.",
    )
    if conversation is None:
        return redirect("proposals:review", project_id=proposal.project_id)
    return redirect("workspace:conversation", pk=conversation.pk)


# --------------------------------------------------------------------- offers
@login_required
def offer_create(request, pk):
    proposal = _owned_proposal(request, pk)
    project = proposal.project
    if project.status != Project.Status.OPEN or proposal.status != Proposal.Status.PENDING:
        messages.error(request, "برای این پیشنهاد نمی‌توان قرارداد فرستاد.")
        return redirect("proposals:review", project_id=project.pk)

    if request.method == "POST":
        form = OfferForm(request.POST, project=project)
        if form.is_valid():
            offer = _run(
                request,
                lambda: services.send_offer(proposal.pk, **form.cleaned_data),
                "پیشنهاد قرارداد برای فریلنسر ارسال شد.",
                "ارسال پیشنهاد قرارداد ناموفق بود. دوباره تلاش کنید.",
            )
            if offer is not None:
                return redirect("proposals:offer", pk=offer.pk)
    else:
        form = OfferForm(
            project=project,
            initial={
                # "9000000" rather than "9000000.00" in the number input.
                "amount": int(proposal.amount) if proposal.amount == int(proposal.amount) else proposal.amount,
                "duration_days": proposal.estimated_days,
            },
        )
    return render(
        request,
        "proposals/offer_form.html",
        {
            "form": form,
            "proposal": proposal,
            "project": project,
            "wallet_balance": wallet.balance(request.user) if wallet.uses_escrow(project) else None,
        },
    )


def _get_offer(request, pk, *, employer=False, freelancer=False):
    """The offer, if the user is one of the allowed sides (404 for everybody else)."""
    offer = get_object_or_404(
        Offer.objects.select_related("proposal__project__employer", "proposal__freelancer"),
        pk=pk,
    )
    user_id = request.user.pk
    allowed = (employer and offer.proposal.project.employer_id == user_id) or (
        freelancer and offer.proposal.freelancer_id == user_id
    )
    if not allowed:
        raise Http404
    return offer


@login_required
def offer_detail(request, pk):
    offer = _get_offer(request, pk, employer=True, freelancer=True)
    proposal = offer.proposal
    conversation = Conversation.objects.filter(
        project=proposal.project_id, freelancer=proposal.freelancer_id
    ).first()
    return render(
        request,
        "proposals/offer_detail.html",
        {
            "offer": offer,
            "proposal": proposal,
            "project": proposal.project,
            "is_employer": proposal.project.employer_id == request.user.pk,
            "is_pending": offer.status == Offer.Status.PENDING,
            "uses_escrow": wallet.uses_escrow(proposal.project),
            "conversation": conversation,
        },
    )


@login_required
@require_POST
def offer_withdraw(request, pk):
    offer = _get_offer(request, pk, employer=True)
    _run(
        request,
        lambda: services.withdraw_offer(offer.pk),
        "پیشنهاد قرارداد پس گرفته شد.",
        "پس‌گرفتن پیشنهاد قرارداد ناموفق بود. دوباره تلاش کنید.",
    )
    return redirect("proposals:offer", pk=offer.pk)


@login_required
@require_POST
def offer_decline(request, pk):
    offer = _get_offer(request, pk, freelancer=True)
    _run(
        request,
        lambda: services.decline_offer(offer.pk),
        "پیشنهاد قرارداد رد شد.",
        "رد پیشنهاد قرارداد ناموفق بود. دوباره تلاش کنید.",
    )
    return redirect("proposals:offer", pk=offer.pk)


@login_required
@require_POST
def offer_accept(request, pk):
    offer = _get_offer(request, pk, freelancer=True)
    contract = _run(
        request,
        lambda: services.accept_offer(offer.pk),
        "قرارداد ثبت شد و فضای کاری پروژه فعال است.",
        "پذیرش قرارداد ناموفق بود. دوباره تلاش کنید.",
    )
    if contract is None:
        return redirect("proposals:offer", pk=offer.pk)
    return redirect("workspace:detail", project_id=contract.project_id)


# ---------------------------------------------------------------- invitations
@login_required
@require_POST
@rate_limit("invite", limit=15, window=600, key_func=lambda request: request.user.pk)
def invitation_send(request, user_id):
    freelancer = get_object_or_404(get_user_model(), pk=user_id)
    project_id = request.POST.get("project", "")
    message = request.POST.get("message", "").strip()
    if not project_id.isdecimal():
        messages.error(request, "پروژه را انتخاب کنید.")
    elif len(message) > 1000:
        messages.error(request, "پیام دعوت حداکثر ۱۰۰۰ نویسه است.")
    else:
        try:
            invitations.invite(int(project_id), request.user, freelancer, message)
        except invitations.InvitationError as e:
            messages.error(request, str(e))
        except DatabaseError:
            messages.error(request, "ارسال دعوت ناموفق بود. دوباره تلاش کنید.")
        else:
            messages.success(request, "دعوت ارسال شد.")
    return redirect(reverse("profiles:public", args=[freelancer.pk]) + "#invite")


@login_required
def invitation_list(request):
    items = Invitation.objects.filter(freelancer=request.user).select_related("project__employer")
    page = Paginator(items, 10).get_page(request.GET.get("page"))
    for i in page:
        i.available = i.project.status == Project.Status.OPEN and i.project.employer.is_active
    return render(request, "proposals/invitations.html", {"page": page})


@login_required
@require_POST
def invitation_decline(request, pk):
    invitation = get_object_or_404(Invitation, pk=pk, freelancer=request.user)
    try:
        invitations.decline(invitation.pk)
    except invitations.InvitationError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "دعوت رد شد.")
    return redirect("proposals:invitations")
