from django.urls import path

from . import views

app_name = "baptism"

urlpatterns = [
    path("", views.BaptismListView.as_view(), name="list"),
    path("new/", views.BaptismCreateView.as_view(), name="add"),
    path("<int:pk>/edit/", views.BaptismUpdateView.as_view(), name="edit"),
    path("<int:pk>/certificate/", views.BaptismCertificateView.as_view(), name="certificate"),
]
