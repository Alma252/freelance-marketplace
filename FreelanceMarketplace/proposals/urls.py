from django.urls import path

from . import views

app_name = "proposals"

urlpatterns = [
    path("projects/<int:project_id>/proposal/", views.proposal_submit, name="submit"),
    path("my-proposals/", views.my_proposals, name="mine"),
    path("proposals/<int:pk>/withdraw/", views.proposal_withdraw, name="withdraw"),
    path("projects/<int:project_id>/proposals/", views.proposals_review, name="review"),
    path("proposals/<int:pk>/accept/", views.proposal_accept, name="accept"),
    path("proposals/<int:pk>/reject/", views.proposal_reject, name="reject"),
]