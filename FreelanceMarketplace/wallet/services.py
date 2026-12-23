"""
Simulated payments. No real money and no bank data is involved.

The database (migration 014) does the bookkeeping: inserting a Transaction changes
the balance, and changing an Escrow writes the Transaction. This module decides
WHEN that may happen and gives clean Persian messages.

Only fixed-price contracts are held in escrow: an hourly contract has no known total.
"""
from django.db import transaction
from django.db.models import F, Sum

from notifications import services as notifications
from projects.models import Project

from .models import Escrow, Transaction, Wallet


class WalletError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def uses_escrow(project):
    return project.pricing_type == Project.PricingType.FIXED


def balance(user):
    return Wallet.objects.filter(user=user).values_list("balance", flat=True).first() or 0


def locked_balance(user):
    """The balance, with the wallet row locked until the surrounding transaction ends."""
    wallet = Wallet.objects.select_for_update().filter(user=user).first()
    return wallet.balance if wallet else 0


def held_amount(user):
    """Money this user (as employer) currently has in escrow."""
    return Escrow.objects.filter(
        status=Escrow.Status.HELD, contract__project__employer=user
    ).aggregate(total=Sum(F("amount") - F("released_amount")))["total"] or 0


@transaction.atomic
def deposit(user, amount):
    """The simulated payment gateway: it always succeeds."""
    Transaction.objects.create(user=user, kind=Transaction.Kind.DEPOSIT, amount=amount)


@transaction.atomic
def withdraw(user, amount):
    if amount > locked_balance(user):
        raise WalletError("موجودی کیف پول کافی نیست.")
    Transaction.objects.create(user=user, kind=Transaction.Kind.WITHDRAW, amount=-amount)


# ----------------------------------------------------------------- contracts
def hold(contract):
    """Put the contract amount aside. Call inside the transaction that signs the contract."""
    Escrow.objects.create(contract=contract, amount=contract.offer.amount)


def held_escrow(project):
    return (
        Escrow.objects.select_related("contract__offer__proposal")
        .filter(contract__project=project, status=Escrow.Status.HELD)
        .first()
    )


def cancel_blocked(project):
    """Unanswered work + held money: cancelling would let the employer keep both."""
    latest = project.deliveries.order_by("-version_no").first()
    return (
        latest is not None
        and latest.status != "approved"  # an approved milestone is already paid
        and held_escrow(project) is not None
    )


@transaction.atomic
def give_back(project_id, freelancer_id):
    """The freelancer voluntarily returns the held money to the employer."""
    project = Project.objects.select_for_update().get(pk=project_id)
    escrow = held_escrow(project)
    if escrow is None or escrow.contract.offer.proposal.freelancer_id != freelancer_id:
        raise WalletError("مبلغی در امانت نیست که بتوانید برگردانید.")
    escrow.status = Escrow.Status.REFUNDED
    escrow.save(update_fields=["status"])
    notifications.on_escrow_closed(project, escrow, freelancer_id)


def project_closed(project, was_held):
    """Tell the right person where the money went (the trigger has already moved it)."""
    if was_held is None or not was_held.remaining:
        return  # nothing was left to move (every milestone had been paid)
    was_held.refresh_from_db(fields=["status"])
    notifications.on_escrow_closed(
        project, was_held, was_held.contract.offer.proposal.freelancer_id
    )
