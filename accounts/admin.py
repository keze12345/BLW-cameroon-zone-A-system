from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Church", {"fields": ("church", "role")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Church", {"fields": ("church", "role")}),)
    list_display = ("username", "get_full_name", "church", "role", "is_active")
    list_filter = UserAdmin.list_filter + ("church", "role")
