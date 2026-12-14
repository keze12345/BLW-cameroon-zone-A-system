from django.urls import path

from . import views

app_name = "followup"

urlpatterns = [
    path("", views.FollowUpListView.as_view(), name="list"),
    path("<int:pk>/", views.FollowUpDetailView.as_view(), name="detail"),
]
