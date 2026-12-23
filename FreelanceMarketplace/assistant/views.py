from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from accounts.ratelimit import rate_limit
from projects.access import get_visible_project

from . import services
from .client import AIError
from .context import matching_projects
from .forms import AskForm
from .models import AIConversation, AIMessage


def member_required(view):
    """Signed-in employers and freelancers; admins have no projects or proposals."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if is_admin(request.user):
            raise PermissionDenied("دستیار هوشمند برای کارفرما و فریلنسر است.")
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def _page(request, conversation=None):
    selected = None
    if request.GET.get("project", "").isdecimal():
        selected = get_visible_project(request.user, int(request.GET["project"]))
    projects = matching_projects(request.user, 15)
    if selected and selected.pk not in {p.pk for p in projects}:
        projects.insert(0, selected)
    task = request.GET.get("task")
    if task not in AIMessage.Task.values:
        task = AIMessage.Task.CHAT
    history = conversation.messages.select_related("project__employer") if conversation else []
    return render(
        request,
        "assistant/chat.html",
        {
            "conversation": conversation,
            "conversations": AIConversation.objects.filter(user=request.user)[:30],
            "chat": services.prepare(request.user, history),
            "tasks": AIMessage.Task.choices,
            "task": task,
            "projects": projects,
            "selected_id": selected.pk if selected else None,
        },
    )


@member_required
def new_chat(request):
    return _page(request)


@member_required
def chat(request, pk):
    return _page(request, get_object_or_404(AIConversation, pk=pk, user=request.user))


@member_required
@require_POST
@rate_limit("assistant", limit=20, window=600, key_func=lambda request: request.user.pk)
def ask(request):
    """JSON for assistant.js; without JavaScript the same form works with a redirect."""
    wants_json = request.headers.get("X-Requested-With") == "fetch"
    form = AskForm(request.POST)
    conversation = None
    try:
        if not form.is_valid():
            raise AIError(next(iter(form.errors.values()))[0])
        d = form.cleaned_data
        if d["conversation"]:
            conversation = get_object_or_404(
                AIConversation, pk=d["conversation"], user=request.user
            )
        project = get_visible_project(request.user, d["project"]) if d["project"] else None
        pair = services.ask(
            request.user, task=d["task"], text=d["text"], project=project,
            conversation=conversation,
        )
    except AIError as e:
        if wants_json:
            return JsonResponse({"error": str(e)}, status=422)
        messages.error(request, str(e))
        return redirect("assistant:chat", conversation.pk) if conversation else redirect("assistant:new")

    conversation = pair[0].conversation
    url = reverse("assistant:chat", args=[conversation.pk])
    if not wants_json:
        return redirect(url)
    html = render_to_string(
        "assistant/_messages.html", {"chat": services.prepare(request.user, pair)}, request
    )
    return JsonResponse({"html": html, "url": url, "conversation": conversation.pk})


@member_required
@require_POST
def delete(request, pk):
    deleted, _ = AIConversation.objects.filter(pk=pk, user=request.user).delete()
    if not deleted:
        raise Http404
    messages.success(request, "گفتگو حذف شد.")
    return redirect("assistant:new")
