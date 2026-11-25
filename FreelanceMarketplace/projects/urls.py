from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("projects/new/", views.project_create, name="create"),
    path("projects/<int:pk>/edit/", views.project_edit, name="edit"),
    path("projects/", views.project_list, name="list"),
    path("projects/<int:pk>/", views.project_detail, name="detail"),
    path("my-projects/", views.my_projects, name="mine"),
    path("projects/<int:pk>/publish/", views.project_publish, name="publish"),
]