from django.urls import path

from . import views

app_name = "wallet"

urlpatterns = [
    path("wallet/", views.wallet_detail, name="detail"),
    path("wallet/deposit/", views.deposit, name="deposit"),
    path("wallet/withdraw/", views.withdraw, name="withdraw"),
]
