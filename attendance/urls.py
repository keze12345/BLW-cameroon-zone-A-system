from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("desk/", views.DeskView.as_view(), name="desk"),
    path("ushers/", views.UshersView.as_view(), name="ushers"),
    path("scan/<str:token>/", views.ScanView.as_view(), name="scan"),
    path("rollcall/<str:kind>/<int:pk>/", views.RollCallView.as_view(), name="rollcall"),
    path("<int:pk>/toggle/", views.ToggleServiceView.as_view(), name="toggle"),
    path("<int:pk>/report/", views.ReportView.as_view(), name="report"),
]
