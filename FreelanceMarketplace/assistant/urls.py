from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("assistant/", views.new_chat, name="new"),
    path("assistant/ask/", views.ask, name="ask"),
    path("assistant/<int:pk>/", views.chat, name="chat"),
    path("assistant/<int:pk>/delete/", views.delete, name="delete"),
]
