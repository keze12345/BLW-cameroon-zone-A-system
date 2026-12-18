from django.conf import settings

from .permissions import is_church_staff, is_overseer


def brand(request):
    return {
        "brand": settings.BRAND,
        "is_church_staff": is_church_staff(request.user),
        "is_overseer": is_overseer(request.user),
        "viewing_church": getattr(request, "viewing_church", None),
    }
