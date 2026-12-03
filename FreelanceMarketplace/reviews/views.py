from django.contrib import messages
from django.db import DatabaseError
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from workspace.access import workspace_access_required

from .forms import ReviewForm
from .services import ReviewError, submit_review


@require_POST
@workspace_access_required()
def review_submit(request, project_id):
    ws = request.workspace  # only the employer and the chosen freelancer get here
    back = reverse("workspace:detail", args=[project_id]) + "#reviews"
    form = ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0])
        return redirect(back)
    try:
        submit_review(
            project_id,
            request.user,
            ws.other_party,
            form.cleaned_data["rating"],
            form.cleaned_data["comment"],
        )
    except ReviewError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "ثبت نظر ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, "نظر و امتیاز شما ثبت شد.")
    return redirect(back)