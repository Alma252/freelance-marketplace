import time
from functools import wraps

from django.core.cache import cache
from django.shortcuts import render


def get_client_ip(request):
    return request.META.get("REMOTE_ADDR", "unknown")


def rate_limit(scope, limit, window, key_func=None):
    """محدودیت تعداد درخواست‌های POST در بازه‌ی window ثانیه."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method != "POST":
                return view(request, *args, **kwargs)

            ident = key_func(request) if key_func else get_client_ip(request)
            key = f"rl:{scope}:{ident}"
            now = time.time()
            hits = [t for t in cache.get(key, []) if now - t < window]

            if len(hits) >= limit:
                retry_after = int(window - (now - hits[0])) + 1
                response = render(
                    request,
                    "accounts/too_many_requests.html",
                    {"retry_after": retry_after},
                    status=429,
                )
                response["Retry-After"] = str(retry_after)
                return response

            hits.append(now)
            cache.set(key, hits, window)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def login_key(request):
    email = (request.POST.get("email") or request.POST.get("username") or "").strip().lower()
    return f"{get_client_ip(request)}:{email}"