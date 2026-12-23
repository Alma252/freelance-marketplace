from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Notification
from .services import mark_read


@login_required
def notification_list(request):
    paginator = Paginator(Notification.objects.filter(user=request.user), 20)
    return render(
        request,
        "notifications/list.html",
        {"page": paginator.get_page(request.GET.get("page"))},
    )


@login_required
@require_POST
def notification_open(request, pk):
    """Marks one of the user's own notifications as read and goes to its page."""
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    mark_read(request.user, pk=pk)
    # `url` is always a path inside the site (CHECK notifications_local_url)
    return redirect(notification.url or "notifications:list")


@login_required
@require_POST
def notification_read_all(request):
    mark_read(request.user)
    return redirect("notifications:list")
