from django.core.management.base import BaseCommand

from core.models import Church
from followup.engine import refresh


class Command(BaseCommand):
    help = "Rebuild the follow-up list for every church (safe to run daily)."

    def handle(self, *args, **opts):
        for church in Church.objects.all():
            s = refresh(church)
            self.stdout.write(f"{church}: opened {s['opened']}, returned {s['returned']}")
