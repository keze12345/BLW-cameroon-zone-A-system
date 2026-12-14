from django.urls import path

from . import pages, views

app_name = "cellreports"

urlpatterns = [
    path("", pages.ReportListView.as_view(), name="list"),
    path("new/", views.NewReportView.as_view(), name="new"),
    path("<int:pk>/", pages.ReportDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.EditReportView.as_view(), name="edit"),
    path("<int:pk>/approve/", views.ApproveView.as_view(), name="approve"),
    path("<int:pk>/remark/", views.RemarkView.as_view(), name="remark"),
]
