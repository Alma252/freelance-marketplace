from django.urls import include, path
from django.contrib import admin

urlpatterns = [
    path('admin/', admin.site.urls),
    path("", include("workspace.urls")),
    path("", include("accounts.urls")),
    path("", include("projects.urls")),
    path("", include("proposals.urls")),
    path("", include("profiles.urls")),
    path("", include("reviews.urls")),
    path("", include("notifications.urls")),
]
