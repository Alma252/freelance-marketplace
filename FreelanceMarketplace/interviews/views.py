from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.ratelimit import rate_limit
from projects.models import Project
from proposals.models import Proposal

from . import services
from .forms import InterviewForm
from .models import Interview

PAST_LIMIT = 20


def _run(request, action, success):
    """Run a service and turn its outcome into a message; True on success."""
    try:
        action()
    except services.InterviewError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "انجام نشد. دوباره تلاش کنید.")
    else:
        messages.success(request, success)
        return True
    return False


@login_required
def interview_list(request):
    items = list(
        Interview.objects.filter(
            Q(proposal__freelancer=request.user) | Q(proposal__project__employer=request.user)
        )
        .select_related("proposal__project__employer", "proposal__freelancer")
        .prefetch_related("slots")
    )
    now = timezone.now()
    for i in items:
        i.project = i.proposal.project
        i.is_employer = i.project.employer_id == request.user.pk
        i.other = i.proposal.freelancer if i.is_employer else i.project.employer
        i.choices = [s for s in i.slots.all() if s.starts_at > now]
    upcoming = sorted(
        (i for i in items if i.is_active),
        key=lambda i: i.starts_at or i.created_at,
    )
    past = [i for i in items if not i.is_active][:PAST_LIMIT]
    return render(request, "interviews/list.html", {"upcoming": upcoming, "past": past})


@login_required
@rate_limit("interview", limit=20, window=600, key_func=lambda request: request.user.pk)
def interview_propose(request, proposal_id):
    proposal = get_object_or_404(
        Proposal.objects.select_related("project", "freelancer"),
        pk=proposal_id, project__employer=request.user,
    )
    project = proposal.project
    if project.status != Project.Status.OPEN or proposal.status != Proposal.Status.PENDING:
        messages.error(request, "برای این پیشنهاد نمی‌توان مصاحبه تعیین کرد.")
        return redirect("proposals:review", project_id=project.pk)

    form = InterviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if _run(request, lambda: services.propose(proposal.pk, **form.cleaned_data),
                "درخواست مصاحبه ارسال شد."):
            return redirect("interviews:list")
    return render(
        request, "interviews/propose.html",
        {"form": form, "proposal": proposal, "project": project},
    )


def _get_interview(request, pk, *, employer=False, freelancer=False):
    """The interview, if the user is one of the allowed sides (404 for everybody else)."""
    interview = get_object_or_404(
        Interview.objects.select_related("proposal__project"), pk=pk
    )
    user_id = request.user.pk
    if (employer and interview.proposal.project.employer_id == user_id) or (
            freelancer and interview.proposal.freelancer_id == user_id):
        return interview
    raise Http404


@login_required
@require_POST
def interview_accept(request, pk):
    interview = _get_interview(request, pk, freelancer=True)
    slot = request.POST.get("slot", "")
    if not slot.isdecimal():
        messages.error(request, "یکی از زمان‌ها را انتخاب کنید.")
    else:
        _run(request, lambda: services.accept(interview.pk, int(slot)), "زمان مصاحبه ثبت شد.")
    return redirect("interviews:list")


@login_required
@require_POST
def interview_decline(request, pk):
    interview = _get_interview(request, pk, freelancer=True)
    _run(request, lambda: services.decline(interview.pk), "درخواست مصاحبه رد شد.")
    return redirect("interviews:list")


@login_required
@require_POST
def interview_cancel(request, pk):
    interview = _get_interview(request, pk, employer=True, freelancer=True)
    _run(request, lambda: services.cancel(interview.pk, request.user), "مصاحبه لغو شد.")
    return redirect("interviews:list")
