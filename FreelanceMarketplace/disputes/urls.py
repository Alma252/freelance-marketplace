from django.urls import path

from . import views

app_name = "disputes"

urlpatterns = [
    path("projects/<int:project_id>/dispute/", views.dispute_open, name="open"),
    path("projects/<int:project_id>/dispute/withdraw/", views.dispute_withdraw, name="withdraw"),
]
