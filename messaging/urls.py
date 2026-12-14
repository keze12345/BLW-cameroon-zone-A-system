from django.urls import path

from . import views

app_name = "messaging"

urlpatterns = [
    path("", views.MessageListView.as_view(), name="list"),
    path("new/", views.ComposeView.as_view(), name="compose"),
    path("<int:pk>/", views.QueueView.as_view(), name="queue"),
    path("send/<int:pk>/", views.OpenWhatsAppView.as_view(), name="open"),
]
