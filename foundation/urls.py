from django.urls import path

from . import views

app_name = "foundation"

urlpatterns = [
    path("", views.BatchListView.as_view(), name="list"),
    path("new/", views.BatchCreateView.as_view(), name="add"),
    path("<int:pk>/", views.BatchDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.BatchUpdateView.as_view(), name="edit"),
    path("enrolment/<int:pk>/certificate/", views.CertificateView.as_view(), name="certificate"),
]
