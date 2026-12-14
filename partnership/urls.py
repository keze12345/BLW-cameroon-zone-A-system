from django.urls import path

from . import views

app_name = "partnership"

urlpatterns = [
    path("records/<str:kind>/<int:pk>/", views.RecordsView.as_view(), name="records"),
    path("", views.DashboardView.as_view(), name="summary"),
    path("new/", views.PartnershipCreateView.as_view(), name="add"),
    path("<int:pk>/edit/", views.PartnershipUpdateView.as_view(), name="edit"),
    path("arms/", views.ArmCreateView.as_view(), name="arms"),
    path("arms/<int:pk>/", views.ArmUpdateView.as_view(), name="arm_edit"),
]
