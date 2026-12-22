from django.urls import path

from . import views

app_name = "profiles"

urlpatterns = [
    path("profile/", views.profile_view, name="me"),
    path("profile/avatar/remove/", views.avatar_remove, name="avatar_remove"),
    path("profile/<slug:kind>/new/", views.item_create, name="item_new"),
    path("profile/<slug:kind>/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("profile/<slug:kind>/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("freelancers/", views.freelancer_list, name="freelancers"),
    path("users/<int:user_id>/", views.profile_public, name="public"),
    path("users/<int:user_id>/avatar/", views.avatar_image, name="avatar"),
    path("portfolio/<int:item_id>/image/", views.portfolio_image, name="portfolio_image"),
]