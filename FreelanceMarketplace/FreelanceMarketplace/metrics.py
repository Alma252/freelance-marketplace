"""
Monitoring: the numbers Prometheus reads from /metrics.

  * requests : how many, how long they took and with which status (the middleware)
  * platform : database, users, projects, disputes, e-mail queue (read at scrape time)

gunicorn runs several processes; they share their counters through the files in
PROMETHEUS_MULTIPROC_DIR (see gunicorn.conf.py). /metrics needs METRICS_TOKEN.
"""
import logging
import os
import secrets
import time

from django.conf import settings
from django.db import DatabaseError
from django.db.models import Count, Min, Sum
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from prometheus_client import (
    CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, Counter, Histogram,
    generate_latest, multiprocess,
)
from prometheus_client.core import GaugeMetricFamily

logger = logging.getLogger(__name__)

REQUESTS = Counter(
    "marketplace_http_requests_total", "Answered requests", ["method", "view", "status"]
)
DURATION = Histogram(
    "marketplace_http_request_duration_seconds", "Time to answer a request", ["view"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
METHODS = {"GET", "HEAD", "POST"}
NOT_COUNTED = {"health", "metrics"}  # asked every few seconds by machines


class MetricsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)
        match = request.resolver_match
        # the URL name, never the path: the number of label values stays small
        view = match.view_name if match else "unknown"
        if view not in NOT_COUNTED:
            method = request.method if request.method in METHODS else "other"
            REQUESTS.labels(method, view, response.status_code).inc()
            DURATION.labels(view).observe(time.perf_counter() - start)
        return response


def _gauge(name, text, value):
    return GaugeMetricFamily(f"marketplace_{name}", text, value=float(value or 0))


def _by_status(name, text, model):
    family = GaugeMetricFamily(f"marketplace_{name}", text, labels=["status"])
    for row in model.objects.values("status").order_by("status").annotate(n=Count("pk")):
        family.add_metric([row["status"]], row["n"])
    return family


def _platform_figures():
    from accounts.models import User
    from disputes.models import Dispute
    from notifications.models import Notification
    from projects.models import Project
    from proposals.models import Contract
    from reports.models import Report
    from wallet.models import Escrow

    yield _by_status("users", "Accounts", User)
    yield _by_status("projects", "Projects", Project)
    yield _gauge("contracts", "Signed contracts", Contract.objects.count())
    yield _gauge("open_disputes", "Disputes waiting for an admin",
                 Dispute.objects.filter(status=Dispute.Status.OPEN).count())
    yield _gauge("open_reports", "Reports waiting for an admin",
                 Report.objects.filter(status=Report.Status.OPEN).count())
    held = Escrow.objects.filter(status=Escrow.Status.HELD).aggregate(
        total=Sum("amount"), paid=Sum("released_amount")
    )
    yield _gauge("escrow_held_toman", "Money held for running contracts",
                 (held["total"] or 0) - (held["paid"] or 0))

    Email = Notification.EmailStatus
    queue = GaugeMetricFamily("marketplace_email_queue", "E-mails not sent", labels=["status"])
    for status in (Email.PENDING, Email.FAILED):
        queue.add_metric([status], Notification.objects.filter(email_status=status).count())
    yield queue
    # grows when the automations service is not running
    oldest = Notification.objects.filter(
        email_status=Email.PENDING, user__status=User.STATUS_ACTIVE
    ).aggregate(first=Min("created_at"))["first"]
    yield _gauge("oldest_pending_email_seconds", "Age of the oldest e-mail in the queue",
                 (timezone.now() - oldest).total_seconds() if oldest else 0)


class PlatformCollector:
    def collect(self):
        try:
            figures = list(_platform_figures())
        except DatabaseError:
            logger.exception("Metrics: the database does not answer")
            yield _gauge("database_up", "1 when the database answers", 0)
            return
        yield _gauge("database_up", "1 when the database answers", 1)
        yield from figures


@never_cache
@require_safe
def metrics(request):
    token = settings.METRICS_TOKEN
    given = request.headers.get("Authorization", "")
    if not token or not secrets.compare_digest(given.encode(), f"Bearer {token}".encode()):
        raise Http404  # do not even say that the page exists

    requests = REGISTRY
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):  # add up all gunicorn processes
        requests = CollectorRegistry()
        multiprocess.MultiProcessCollector(requests)
    platform = CollectorRegistry()
    platform.register(PlatformCollector())
    return HttpResponse(
        generate_latest(requests) + generate_latest(platform), content_type=CONTENT_TYPE_LATEST
    )
