from django.urls import path

from . import views

app_name = "leaders"

urlpatterns = [
    path("", views.MyMembersView.as_view(), name="members"),
    path("logins/", views.LoginsView.as_view(), name="logins"),
    path("person/<int:pk>/edit/", views.EditMemberView.as_view(), name="edit"),
    path("<str:kind>/<int:pk>/new/", views.NewMemberView.as_view(), name="new"),
    path("<str:kind>/<int:pk>/add/", views.AddExistingView.as_view(), name="add"),
    path("<str:kind>/<int:pk>/remove/<int:person_pk>/", views.RemoveMemberView.as_view(), name="remove"),
]
