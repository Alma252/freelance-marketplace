"""
Rules of the private conversations (before AND during a contract).

Participants: the employer of the project and the freelancer of the conversation.
Nobody else may read or write, admins included.

Writing is possible
  * before the contract: while the project is open and the proposal is pending
  * during the contract: only with the freelancer whose proposal was accepted
In every other case the history stays readable.
"""
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404

from notifications import services as notifications
from projects.lifecycle import MESSAGING_STATUSES
from projects.models import Project
from proposals.models import Proposal

from .models import Conversation, Message
from .services import mark_read

MESSAGES_PER_PAGE = 50


class MessagingError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def get_conversation(user, conversation_id):
    """The conversation if `user` takes part in it; 403 otherwise, 404 if unknown."""
    conversation = get_object_or_404(
        Conversation.objects.select_related("project__employer", "freelancer"),
        pk=conversation_id,
    )
    if user.pk not in (conversation.project.employer_id, conversation.freelancer_id):
        raise PermissionDenied("شما به این گفتگو دسترسی ندارید.")
    return conversation


def conversation_proposal(conversation):
    """The proposal behind a conversation (UNIQUE(project, freelancer))."""
    return Proposal.objects.get(
        project_id=conversation.project_id, freelancer_id=conversation.freelancer_id
    )


def can_write(project, proposal):
    if project.status == Project.Status.OPEN:
        return proposal.status == Proposal.Status.PENDING
    return (
        project.status in MESSAGING_STATUSES
        and proposal.status == Proposal.Status.ACCEPTED
    )


@transaction.atomic
def send_message(conversation, sender, body):
    # the lock keeps the project status stable until the message is stored
    project = Project.objects.select_for_update().get(pk=conversation.project_id)
    if not can_write(project, conversation_proposal(conversation)):
        raise MessagingError("در این وضعیت امکان ارسال پیام وجود ندارد.")
    message = Message.objects.create(
        conversation=conversation, project=project, sender=sender, body=body
    )
    recipient_id = (
        conversation.freelancer_id
        if sender.pk == project.employer_id
        else project.employer_id
    )
    notifications.on_message(conversation, message, recipient_id)
    return message


def chat_context(conversation, user, page_number):
    """
    Template context of `workspace/_chat.html`: newest page first, older pages via
    ?page=N. Showing a page marks the other party's messages on it as read.
    """
    paginator = Paginator(
        Message.objects.filter(conversation=conversation).select_related("sender"),
        MESSAGES_PER_PAGE,
    )
    page = paginator.get_page(page_number or paginator.num_pages)
    chat_messages = list(page.object_list)
    new_ids = {m.pk for m in chat_messages if m.sender_id != user.pk and m.read_at is None}
    if new_ids:
        mark_read(new_ids)
    notifications.on_conversation_opened(conversation, user)
    return {"page": page, "chat_messages": chat_messages, "new_ids": new_ids}
