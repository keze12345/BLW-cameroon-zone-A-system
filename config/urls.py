from django.contrib import admin
from django.urls import include, path

from core.media import private_media

urlpatterns = [
    path("media/<path:path>", private_media, name="private_media"),
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("people/", include("people.urls")),
    path("structure/", include("structure.urls")),
    path("foundation/", include("foundation.urls")),
    path("baptism/", include("baptism.urls")),
    path("partnership/", include("partnership.urls")),
    path("leaders/", include("leaders.urls")),
    path("messages/", include("messaging.urls")),
    path("attendance/", include("attendance.urls")),
    path("cards/", include("cards.urls")),
    path("cell-reports/", include("cellreports.urls")),
    path("follow-up/", include("followup.urls")),
    path("birthdays/", include("birthdays.urls")),
    path("finance/", include("finance.urls")),
    path("awards/", include("awards.urls")),
    path("", include("core.urls")),
]
