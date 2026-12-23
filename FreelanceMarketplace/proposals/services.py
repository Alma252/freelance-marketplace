"""
Hiring workflow: proposal -> (shortlist, conversation) -> offer -> contract.

Every function runs in one transaction and takes its locks in the same order
(project row first, then the proposal), so parallel requests wait for each other
instead of deadlocking or both succeeding. The database triggers of migration 008
enforce the same rules; this module adds clean error messages.

The views decide WHO may call a function; these functions decide WHEN it is allowed.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notifications import services as notifications
from projects.models import Project
from wallet import services as wallet
from workspace.models import Conversation

from .models import Contract, Milestone, Offer, Proposal


class HiringError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


class InsufficientFunds(HiringError):
    pass


def _lock(proposal_id):
    """Lock the project and then the proposal; returns fresh copies of both."""
    project_id = Proposal.objects.values_list("project_id", flat=True).get(pk=proposal_id)
    project = Project.objects.select_for_update().get(pk=project_id)
    proposal = Proposal.objects.select_for_update().get(pk=proposal_id)
    return project, proposal


def _require_negotiable(project, proposal):
    if project.status != Project.Status.OPEN:
        raise HiringError("این پروژه دیگر باز نیست.")
    if proposal.status != Proposal.Status.PENDING:
        raise HiringError("این پیشنهاد دیگر در انتظار بررسی نیست.")


# ------------------------------------------------------------------ proposals
@transaction.atomic
def send_proposal(project, freelancer, **fields):
    proposal = Proposal.objects.create(project=project, freelancer=freelancer, **fields)
    notifications.on_proposal_sent(project, proposal)
    return proposal


@transaction.atomic
def set_shortlisted(proposal_id, shortlisted):
    project, proposal = _lock(proposal_id)
    _require_negotiable(project, proposal)
    proposal.shortlisted_at = timezone.now() if shortlisted else None
    proposal.save(update_fields=["shortlisted_at"])
    return proposal


@transaction.atomic
def reject_proposal(proposal_id):
    """The employer rejects ONE proposal; its pending offer (if any) becomes voided."""
    project, proposal = _lock(proposal_id)
    if proposal.status != Proposal.Status.PENDING:
        raise HiringError("فقط پیشنهاد در انتظار قابل رد است.")
    proposal.status = Proposal.Status.REJECTED
    proposal.save(update_fields=["status"])
    notifications.on_proposal_rejected(project, proposal.freelancer_id)
    return proposal


@transaction.atomic
def withdraw_proposal(proposal_id):
    """The freelancer withdraws; a pending offer (if any) becomes voided."""
    project, proposal = _lock(proposal_id)
    if proposal.status != Proposal.Status.PENDING:
        raise HiringError("فقط پیشنهاد در انتظار قابل انصراف است.")
    proposal.status = Proposal.Status.WITHDRAWN
    proposal.save(update_fields=["status"])
    notifications.on_proposal_withdrawn(project, proposal)
    return proposal


@transaction.atomic
def start_conversation(proposal_id):
    """
    Open (or return) the conversation with the freelancer of a proposal.
    Changes neither the project nor any proposal.
    """
    project, proposal = _lock(proposal_id)
    existing = Conversation.objects.filter(
        project=project, freelancer_id=proposal.freelancer_id
    ).first()
    if existing:
        return existing  # the history stays readable in every status
    _require_negotiable(project, proposal)
    return Conversation.objects.create(
        project=project, freelancer_id=proposal.freelancer_id
    )


# --------------------------------------------------------------------- offers
@transaction.atomic
def send_offer(proposal_id, *, amount, duration_days, terms, milestones=()):
    """`milestones`: optional [(title, amount), ...] that split a fixed price."""
    project, proposal = _lock(proposal_id)
    _require_negotiable(project, proposal)
    if Offer.objects.filter(proposal=proposal, status=Offer.Status.PENDING).exists():
        raise HiringError(
            "یک پیشنهاد قرارداد در انتظار پاسخ دارید. برای تغییر شرایط، اول آن را پس بگیرید."
        )
    if milestones:
        if not wallet.uses_escrow(project):
            raise HiringError("مرحله‌بندی فقط برای پروژه‌ی قیمت ثابت است.")
        if not 2 <= len(milestones) <= 5 or sum(part for _, part in milestones) != amount:
            raise HiringError("۲ تا ۵ مرحله تعریف کنید که جمع مبلغشان برابر مبلغ قرارداد باشد.")
    if wallet.uses_escrow(project) and amount > wallet.balance(project.employer):
        raise InsufficientFunds(
            "موجودی کیف پول شما کمتر از مبلغ قرارداد است. اول کیف پول را شارژ کنید؛ "
            "این مبلغ هنگام پذیرش قرارداد در امانت می‌ماند."
        )
    offer = Offer.objects.create(
        proposal=proposal, amount=amount, duration_days=duration_days, terms=terms
    )
    Milestone.objects.bulk_create(
        Milestone(offer=offer, position=i, title=title, amount=part)
        for i, (title, part) in enumerate(milestones, start=1)
    )
    notifications.on_offer_sent(project, offer)
    return offer


def _lock_pending_offer(offer_id):
    proposal_id = Offer.objects.values_list("proposal_id", flat=True).get(pk=offer_id)
    project, proposal = _lock(proposal_id)
    offer = Offer.objects.select_for_update().get(pk=offer_id)
    if offer.status != Offer.Status.PENDING:
        raise HiringError(
            "این پیشنهاد قرارداد دیگر در انتظار پاسخ نیست (وضعیت: %s)."
            % offer.get_status_display()
        )
    return project, proposal, offer


def _answer(offer, status):
    offer.status = status
    offer.responded_at = timezone.now()
    offer.save(update_fields=["status", "responded_at"])


@transaction.atomic
def withdraw_offer(offer_id):
    project, _, offer = _lock_pending_offer(offer_id)
    _answer(offer, Offer.Status.WITHDRAWN)
    notifications.on_offer_withdrawn(project, offer)
    return offer


@transaction.atomic
def decline_offer(offer_id):
    """Only the offer is closed: the proposal stays pending, so talks can go on."""
    project, _, offer = _lock_pending_offer(offer_id)
    _answer(offer, Offer.Status.DECLINED)
    notifications.on_offer_declined(project, offer)
    return offer


def accept_offer(offer_id):
    """See `_sign`. If the employer cannot pay, nothing changes and they are told."""
    try:
        return _sign(offer_id)
    except InsufficientFunds:
        # outside the rolled-back transaction, so the notification is kept
        offer = Offer.objects.select_related("proposal__project").get(pk=offer_id)
        notifications.on_escrow_unfunded(offer.proposal.project, offer)
        raise


@transaction.atomic
def _sign(offer_id):
    """
    The freelancer accepts -> the contract starts. All or nothing:
      1. the offer becomes accepted
      2. the proposal becomes accepted; the database triggers then move the project
         to in_progress, reject the other pending proposals and void their offers
      3. the contract is created (UNIQUE(project_id): at most one per project)
         and, for a fixed price, the amount moves from the employer's wallet to escrow
      4. the conversation exists, so the workspace continues the same history
      5. the employer and the rejected freelancers are notified
    """
    project, proposal, offer = _lock_pending_offer(offer_id)
    _require_negotiable(project, proposal)
    escrow = wallet.uses_escrow(project)
    if escrow and offer.amount > wallet.locked_balance(project.employer):
        raise InsufficientFunds("موجودی کیف پول کارفرما برای این قرارداد کافی نیست.")

    # read before the trigger rejects them
    losing_freelancers = list(
        Proposal.objects.filter(project=project, status=Proposal.Status.PENDING)
        .exclude(pk=proposal.pk)
        .values_list("freelancer_id", flat=True)
    )

    _answer(offer, Offer.Status.ACCEPTED)
    proposal.status = Proposal.Status.ACCEPTED
    proposal.save(update_fields=["status"])

    contract = Contract.objects.create(
        project=project,
        offer=offer,
        due_date=timezone.localdate() + timedelta(days=offer.duration_days),
    )
    if escrow:
        wallet.hold(contract)
    Conversation.objects.get_or_create(
        project=project, freelancer_id=proposal.freelancer_id
    )
    notifications.on_offer_accepted(project, offer)
    for freelancer_id in losing_freelancers:
        notifications.on_proposal_rejected(project, freelancer_id)
    return contract
