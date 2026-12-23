import logging
import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render

logger = logging.getLogger(__name__)


def get_client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if settings.BEHIND_HTTPS_PROXY and forwarded:
        # the last address was added by our own proxy; earlier ones can be forged
        return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def over_limit(scope, ident, limit, window):
    """
    Count one use. Returns 0 while allowed, otherwise the seconds to wait
    (at most `limit` uses in `window` seconds).
    """
    key = f"rl:{scope}:{ident}"
    now = time.time()
    hits = [t for t in cache.get(key, []) if now - t < window]
    if len(hits) >= limit:
        return int(window - (now - hits[0])) + 1
    hits.append(now)
    cache.set(key, hits, window)
    return 0


def rate_limit(scope, limit, window, key_func=None):
    """محدودیت تعداد درخواست‌های POST در بازه‌ی window ثانیه."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method != "POST":
                return view(request, *args, **kwargs)

            ident = key_func(request) if key_func else get_client_ip(request)
            retry_after = over_limit(scope, ident, limit, window)
            if retry_after:
                logger.warning("Rate limit reached: %s from %s", scope, get_client_ip(request))
                response = render(
                    request,
                    "accounts/too_many_requests.html",
                    {"retry_after": retry_after},
                    status=429,
                )
                response["Retry-After"] = str(retry_after)
                return response

            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def login_key(request):
    email = (request.POST.get("email") or request.POST.get("username") or "").strip().lower()
    return f"{get_client_ip(request)}:{email}"