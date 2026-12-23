from django.urls import path

from . import views

app_name = "interviews"

urlpatterns = [
    path("interviews/", views.interview_list, name="list"),
    path("proposals/<int:proposal_id>/interview/", views.interview_propose, name="propose"),
    path("interviews/<int:pk>/accept/", views.interview_accept, name="accept"),
    path("interviews/<int:pk>/decline/", views.interview_decline, name="decline"),
    path("interviews/<int:pk>/cancel/", views.interview_cancel, name="cancel"),
]
