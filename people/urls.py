from django.urls import path

from . import views

app_name = "people"

urlpatterns = [
    path("", views.PersonListView.as_view(), name="list"),
    path("add/", views.PersonCreateView.as_view(), name="add"),
    path("first-timer/", views.FirstTimerQuickAddView.as_view(), name="first_timer"),
    path("<int:pk>/", views.PersonDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.PersonUpdateView.as_view(), name="edit"),
    path("<int:pk>/status/", views.PersonStatusView.as_view(), name="status"),
]
