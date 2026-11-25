from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from projects.models import Project

from .forms import ProposalForm
from .models import Proposal


@login_required
def proposal_submit(request, project_id):
    if is_admin(request.user):
        raise PermissionDenied("مدیر اجازه‌ی ارسال پیشنهاد ندارد.")

    project = get_object_or_404(Project, pk=project_id)
    if project.status != Project.Status.OPEN:
        raise Http404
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
                with transaction.atomic():
                    Proposal.objects.create(
                        project=project,
                        freelancer=request.user,
                        amount=d["amount"],
                        cover_letter=d["cover_letter"],
                        estimated_days=d["estimated_days"],
                        estimated_hours=d.get("estimated_hours"),
                        status=Proposal.Status.PENDING,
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
        form = ProposalForm(project=project)
    return render(
        request, "proposals/proposal_form.html", {"form": form, "project": project}
    )


@login_required
def my_proposals(request):
    proposals = (
        Proposal.objects.filter(freelancer=request.user)
        .select_related("project")
        .order_by("-created_at")
    )
    return render(request, "proposals/my_proposals.html", {"proposals": proposals})


@login_required
@require_POST
def proposal_withdraw(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk, freelancer=request.user)
    if proposal.status != Proposal.Status.PENDING:
        messages.error(request, "فقط پیشنهاد در انتظار قابل انصراف است.")
        return redirect("proposals:mine")
    try:
        proposal.status = Proposal.Status.WITHDRAWN
        proposal.save(update_fields=["status"])
    except DatabaseError:
        messages.error(request, "انصراف ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "پیشنهاد شما پس گرفته شد.")
    return redirect("proposals:mine")