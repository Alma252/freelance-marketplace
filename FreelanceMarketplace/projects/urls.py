from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("projects/new/", views.project_create, name="create"),
    path("projects/<int:pk>/edit/", views.project_edit, name="edit"),
    path("projects/", views.project_list, name="list"),
    path("projects/<int:pk>/", views.project_detail, name="detail"),
    path("my-projects/", views.my_projects, name="mine"),
    path("saved-projects/", views.saved_list, name="saved"),
    path("projects/<int:pk>/save/", views.project_save, name="save"),
    path("projects/<int:pk>/publish/", views.project_publish, name="publish"),
    path("projects/<int:pk>/cancel/", views.project_cancel, name="cancel"),
    path("projects/suggest/", views.project_suggest, name="suggest"),
]
