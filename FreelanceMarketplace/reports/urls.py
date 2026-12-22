from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("reports/", views.my_reports, name="mine"),
    path("reports/user/<int:user_id>/", views.report_user, name="user"),
    path("reports/project/<int:project_id>/", views.report_project, name="project"),
]
