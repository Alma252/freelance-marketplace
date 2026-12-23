from django.urls import include, path

from .health import health
from .metrics import metrics

urlpatterns = [
    path("health/", health, name="health"),
    path("metrics", metrics, name="metrics"),
    path("admin/", include("panel.urls")),
    path("", include("workspace.urls")),
    path("", include("accounts.urls")),
    path("", include("projects.urls")),
    path("", include("proposals.urls")),
    path("", include("profiles.urls")),
    path("", include("reviews.urls")),
    path("", include("notifications.urls")),
    path("", include("reports.urls")),
    path("", include("assistant.urls")),
    path("", include("wallet.urls")),
    path("", include("disputes.urls")),
    path("", include("interviews.urls")),
]
