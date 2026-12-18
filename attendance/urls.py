from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("desk/", views.DeskView.as_view(), name="desk"),
    path("ushers/", views.UshersView.as_view(), name="ushers"),
    path("services/", views.ServicesView.as_view(), name="services"),
    path("services/<int:pk>/edit/", views.ServiceUpdateView.as_view(), name="service_edit"),
    path("services/<int:pk>/delete/", views.ServiceDeleteView.as_view(), name="service_delete"),
    path("roster/", views.RosterView.as_view(), name="roster"),
    path("scan/", views.ScanPageView.as_view(), name="scan_live"),
    path("scan/mark/", views.ScanMarkView.as_view(), name="scan_mark"),
    path("scan/<str:token>/", views.ScanView.as_view(), name="scan"),
    path("rollcall/<str:kind>/<int:pk>/", views.RollCallView.as_view(), name="rollcall"),
    path("<int:pk>/toggle/", views.ToggleServiceView.as_view(), name="toggle"),
    path("<int:pk>/report/", views.ReportView.as_view(), name="report"),
]
