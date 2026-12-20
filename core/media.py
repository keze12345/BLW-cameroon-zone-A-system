import mimetypes
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404

from finance.access import can_use_finance
from finance.models import Transaction
from people.models import Person

from .permissions import is_church_staff, is_overseer, visible_churches


@login_required
def private_media(request, path):
    if path.startswith("people/photos/"):
        if not (is_church_staff(request.user) or is_overseer(request.user)):
            raise PermissionDenied
        if not Person.objects.filter(
            church__in=visible_churches(request.user), photo=path
        ).exists():
            raise Http404
    elif path.startswith("receipts/"):
        if not can_use_finance(request.user):
            raise PermissionDenied
        if not Transaction.objects.filter(
            church_id=request.user.church_id, receipt=path
        ).exists():
            raise Http404
    else:
        raise Http404

    media_root = Path(settings.MEDIA_ROOT).resolve()
    media_path = (media_root / path).resolve()
    try:
        media_path.relative_to(media_root)
    except ValueError:
        raise Http404 from None
    try:
        file_handle = media_path.open("rb")
    except FileNotFoundError:
        raise Http404 from None

    content_type = mimetypes.guess_type(media_path.name)[0]
    return FileResponse(
        file_handle,
        content_type=content_type or "application/octet-stream",
    )
