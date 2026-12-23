from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.models import is_admin
from accounts.ratelimit import rate_limit

from . import services
from .forms import AmountForm
from .models import Transaction

wallet_rate_limit = rate_limit("wallet", 10, 600, key_func=lambda r: str(r.user.pk))


def _no_admin(request):
    if is_admin(request.user):
        raise PermissionDenied("مدیر کیف پول ندارد.")


@login_required
def wallet_detail(request):
    _no_admin(request)
    history = Transaction.objects.filter(user=request.user).select_related("contract__project")
    return render(
        request,
        "wallet/wallet.html",
        {
            "balance": services.balance(request.user),
            "held": services.held_amount(request.user),
            "page": Paginator(history, 10).get_page(request.GET.get("page")),
        },
    )


def _change(request, action, success):
    _no_admin(request)
    form = AmountForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["amount"][0])
        return redirect("wallet:detail")
    try:
        action(request.user, form.cleaned_data["amount"])
    except services.WalletError as e:
        messages.error(request, str(e))
    except DatabaseError:
        messages.error(request, "تراکنش ناموفق بود. دوباره تلاش کنید.")
    else:
        messages.success(request, success)
    return redirect("wallet:detail")


@login_required
@require_POST
@wallet_rate_limit
def deposit(request):
    return _change(request, services.deposit, "کیف پول شارژ شد (پرداخت آزمایشی).")


@login_required
@require_POST
@wallet_rate_limit
def withdraw(request):
    return _change(request, services.withdraw, "برداشت ثبت شد (آزمایشی).")
