"""Lets an overseer look at one church read-only, as that church's pastor would see it."""
from django.db import transaction
from django.http import HttpResponseForbidden

from .permissions import is_overseer, visible_churches

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
FREE_PATHS = ("/zone/", "/accounts/logout/")  # zone pages and logout always work normally


class ViewAsChurchMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        pk = request.session.get("view_church") if user.is_authenticated else None
        if not pk or not is_overseer(user) or request.path.startswith(FREE_PATHS):
            return self.get_response(request)
        church = visible_churches(user).filter(pk=pk).first()
        if church is None:
            request.session.pop("view_church", None)
            return self.get_response(request)
        if request.method not in SAFE_METHODS:
            return HttpResponseForbidden(
                f"You are viewing {church.name} read-only. Nothing can be changed from here. "
                "Go back to the zone to leave this view.")
        if request.path.startswith("/finance/") and not request.path.startswith("/finance/summary/"):
            return HttpResponseForbidden(
                "The zone sees each church's finance totals only (Finance, Monthly summary). "
                "Individual entries, givers and the audit log stay with the church.")
        user.church, user.role = church, "pastor"
        request.viewing_church = church
        with transaction.atomic():
            response = self.get_response(request)
            transaction.set_rollback(True)  # looking never changes anything, even by accident
        return response
