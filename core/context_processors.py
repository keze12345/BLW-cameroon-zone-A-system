from django.conf import settings

from .permissions import is_church_staff


def brand(request):
    return {
        "brand": settings.BRAND,
        "is_church_staff": is_church_staff(request.user),
    }
