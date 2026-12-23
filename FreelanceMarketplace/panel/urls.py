from django.urls import path

from disputes import views as disputes

from . import views

app_name = "panel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("users/", views.user_list, name="users"),
    path("users/<int:pk>/", views.user_detail, name="user"),
    path("users/<int:pk>/status/", views.user_set_status, name="user_status"),
    path("catalog/<slug:kind>/", views.catalog, name="catalog"),
    path("catalog/<slug:kind>/add/", views.catalog_save, name="catalog_add"),
    path("catalog/<slug:kind>/<int:pk>/rename/", views.catalog_save, name="catalog_rename"),
    path("catalog/<slug:kind>/<int:pk>/delete/", views.catalog_delete, name="catalog_delete"),
    path("reports/", views.report_list, name="reports"),
    path("reports/<int:pk>/", views.report_detail, name="report"),
    path("reports/<int:pk>/close/", views.report_close, name="report_close"),
    path("reports/<int:pk>/cancel-project/", views.report_cancel_project, name="report_cancel_project"),
    path("disputes/", disputes.admin_list, name="disputes"),
    path("disputes/<int:pk>/", disputes.admin_detail, name="dispute"),
    path("disputes/<int:pk>/resolve/", disputes.admin_resolve, name="dispute_resolve"),
    path("disputes/<int:pk>/files/<int:delivery_id>/", disputes.admin_file, name="dispute_file"),
]
