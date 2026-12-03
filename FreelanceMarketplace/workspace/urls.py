from django.urls import path

from . import views

app_name = "workspace"

urlpatterns = [
    path("workspaces/", views.workspace_list, name="list"),
    path("projects/<int:project_id>/workspace/", views.workspace_detail, name="detail"),
    path("projects/<int:project_id>/workspace/cancel/", views.workspace_cancel, name="cancel"),
    path("projects/<int:project_id>/workspace/messages/send/", views.message_send, name="message_send"),
    path("projects/<int:project_id>/workspace/deliveries/new/", views.delivery_submit, name="delivery_submit"),
    path("projects/<int:project_id>/workspace/deliveries/<int:delivery_id>/approve/", views.delivery_approve, name="delivery_approve"),
    path("projects/<int:project_id>/workspace/deliveries/<int:delivery_id>/revision/", views.delivery_revision, name="delivery_revision"),
    path("projects/<int:project_id>/workspace/deliveries/<int:delivery_id>/file/", views.delivery_download, name="delivery_download"),
]