from django.contrib import admin

# Register your models here.

from .models import ClassGroup, FoundationSetup  # noqa: E402
admin.site.register([ClassGroup, FoundationSetup])

