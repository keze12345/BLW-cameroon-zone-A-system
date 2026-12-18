from django.urls import path
from . import views
from .deletion import ConfirmDeleteView
from .importer import ImportPeopleView
from .zone_awards import ZoneAwardsView
from .zone import ExitViewView, ViewChurchView, ZoneChurchesView, ZoneDashboardView, ZoneLoginsView

urlpatterns = [
    path("", views.home, name="home"),
    path("zone/", ZoneDashboardView.as_view(), name="zone_dashboard"),
    path("zone/churches/", ZoneChurchesView.as_view(), name="zone_churches"),
    path("zone/logins/", ZoneLoginsView.as_view(), name="zone_logins"),
    path("zone/awards/", ZoneAwardsView.as_view(), name="zone_awards"),
    path("zone/view/<int:pk>/", ViewChurchView.as_view(), name="zone_view_church"),
    path("zone/exit/", ExitViewView.as_view(), name="zone_exit"),
    path("import/people/", ImportPeopleView.as_view(), name="import_people"),
    path("remove/<slug:key>/<int:pk>/", ConfirmDeleteView.as_view(), name="confirm_delete"),
]
