from django.urls import include, path

urlpatterns = [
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
]
