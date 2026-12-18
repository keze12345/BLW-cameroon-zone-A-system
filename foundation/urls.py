from django.urls import path

from . import tabs, views

app_name = "foundation"

urlpatterns = [
    path("", views.BatchListView.as_view(), name="list"),
    path("new/", views.BatchCreateView.as_view(), name="add"),
    path("setup/", views.SetupView.as_view(), name="setup"),
    path("teachers/", tabs.TeachersView.as_view(), name="teachers"),
    path("classes/", tabs.ClassesView.as_view(), name="classes"),
    path("lessons/", tabs.LessonsView.as_view(), name="lessons"),
    path("enrol/", tabs.EnrolView.as_view(), name="enrol"),
    path("assign-students/", tabs.AssignStudentsView.as_view(), name="assign_students"),
    path("assign-teachers/", tabs.AssignTeachersView.as_view(), name="assign_teachers"),
    path("graduates/", tabs.GraduatesView.as_view(), name="graduates"),
    path("<int:pk>/", views.BatchDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.BatchUpdateView.as_view(), name="edit"),
    path("enrolment/<int:pk>/certificate/", views.CertificateView.as_view(), name="certificate"),
]
