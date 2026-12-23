"""Account status changes, made by an admin in the panel."""
from django.db import transaction

from .models import Admin, User, UserStatusChange


class AccountError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


@transaction.atomic
def set_user_status(user_id, admin, new_status, reason=""):
    """
    Activate, deactivate or block an account and record who did it.

    A user who is not active is signed out at the next request, because Django loads
    the user of a session only while `User.is_active` is true.
    """
    if new_status not in dict(User.STATUS_CHOICES):
        raise AccountError("وضعیت انتخاب‌شده نامعتبر است.")
    user = User.objects.select_for_update().get(pk=user_id)
    if Admin.objects.filter(user_id=user_id).exists():
        # otherwise the admins could lock everyone out of the panel
        raise AccountError("وضعیت حساب مدیر از پنل قابل تغییر نیست.")
    if user.status == new_status:
        raise AccountError("حساب همین حالا در این وضعیت است.")
    if new_status != User.STATUS_ACTIVE and not reason.strip():
        raise AccountError("برای غیرفعال یا مسدود کردن حساب، دلیل را بنویسید.")

    UserStatusChange.objects.create(
        user=user, admin=admin, old_status=user.status, new_status=new_status,
        reason=reason.strip(),
    )
    user.status = new_status
    user.save(update_fields=["status"])
    return user
