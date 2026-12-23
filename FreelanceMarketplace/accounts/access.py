from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import is_admin


def admin_required(view):
    """Only accounts with a row in `admins`. Others get 403, visitors the login page."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied("این بخش فقط برای مدیر است.")
        return view(request, *args, **kwargs)

    return login_required(wrapper)
