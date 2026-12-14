from django.core.management.base import BaseCommand

from core.models import Church
from finance.models import Category, FinanceSetup
from structure.models import Department

# (name, needs_purpose)
INCOME = [("Tithe", False), ("Offering", False), ("First fruits", False),
          ("Special seed", True), ("Other income", False)]
EXPENSE = ["Rent", "Utilities", "Welfare", "Equipment", "Transport", "Other expense"]


class Command(BaseCommand):
    help = "Create default finance categories and link the Finance department."

    def handle(self, *args, **opts):
        for church in Church.objects.all():
            # the first version created a plain "Seed" category; turn it into Special seed
            old = Category.objects.filter(church=church, kind="income", name="Seed")
            if old.exists() and not Category.objects.filter(church=church, name="Special seed").exists():
                old.update(name="Special seed")
            for name, needs in INCOME:
                Category.objects.update_or_create(church=church, kind="income", name=name,
                                                  defaults={"needs_purpose": needs})
            for name in EXPENSE:
                Category.objects.get_or_create(church=church, kind="expense", name=name)
            if FinanceSetup.objects.filter(church=church).exists():
                continue
            found = list(Department.objects.filter(church=church, name__icontains="financ"))
            if len(found) == 1:
                FinanceSetup.objects.create(church=church, department=found[0])
                self.stdout.write(f"{church}: linked to '{found[0].name}' (head: {found[0].head})")
            else:
                self.stdout.write(self.style.WARNING(
                    f"{church}: {len(found)} matching departments. Pick one in admin > Finance setups."))
