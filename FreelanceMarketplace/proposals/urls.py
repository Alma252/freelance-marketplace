from django.urls import path

from . import views

app_name = "proposals"

urlpatterns = [
    path("projects/<int:project_id>/proposal/", views.proposal_submit, name="submit"),
    path("my-proposals/", views.my_proposals, name="mine"),
    path("invitations/", views.invitation_list, name="invitations"),
    path("invitations/<int:pk>/decline/", views.invitation_decline, name="invitation_decline"),
    path("users/<int:user_id>/invite/", views.invitation_send, name="invite"),
    path("proposals/<int:pk>/withdraw/", views.proposal_withdraw, name="withdraw"),
    path("projects/<int:project_id>/proposals/", views.proposals_review, name="review"),
    path("proposals/<int:pk>/shortlist/", views.proposal_shortlist, name="shortlist"),
    path("proposals/<int:pk>/reject/", views.proposal_reject, name="reject"),
    path("proposals/<int:pk>/conversation/", views.conversation_start, name="conversation_start"),
    path("proposals/<int:pk>/offer/", views.offer_create, name="offer_create"),
    path("offers/<int:pk>/", views.offer_detail, name="offer"),
    path("offers/<int:pk>/accept/", views.offer_accept, name="offer_accept"),
    path("offers/<int:pk>/decline/", views.offer_decline, name="offer_decline"),
    path("offers/<int:pk>/withdraw/", views.offer_withdraw, name="offer_withdraw"),
]
