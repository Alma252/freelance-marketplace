from django.urls import include, path

urlpatterns = [
    path("", include("accounts.urls")),
    path("", include("projects.urls")),
    path("", include("proposals.urls")),
    path("", include("profiles.urls")),
]