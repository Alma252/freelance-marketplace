from django.urls import path

from . import views

app_name = "profiles"

urlpatterns = [
    path("profile/", views.profile_view, name="me"),
    path("users/<int:user_id>/", views.profile_public, name="public"),
]