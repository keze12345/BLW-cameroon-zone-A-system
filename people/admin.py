from django.contrib import admin

from .models import Person


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("full_name", "church", "status", "phone", "joined_on")
    list_filter = ("church", "status", "gender")
    search_fields = ("first_name", "last_name", "phone", "email")
    raw_id_fields = ("user", "created_by")
