from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("projects/<int:project_id>/workspace/review/", views.review_submit, name="submit"),
]