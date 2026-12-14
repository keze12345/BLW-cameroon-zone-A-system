from django.contrib import admin

from .models import Cell, CellMembership, Department, DepartmentMembership, SeniorCell


@admin.register(SeniorCell)
class SeniorCellAdmin(admin.ModelAdmin):
    list_display = ("name", "church", "leader", "is_active")
    list_filter = ("church", "is_active")
    raw_id_fields = ("leader",)


@admin.register(Cell)
class CellAdmin(admin.ModelAdmin):
    list_display = ("name", "church", "senior_cell", "leader", "bible_teacher", "is_active")
    list_filter = ("church", "is_active")
    raw_id_fields = ("leader", "bible_teacher")


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "church", "head", "is_active")
    list_filter = ("church", "is_active")
    raw_id_fields = ("head",)


admin.site.register(CellMembership)
admin.site.register(DepartmentMembership)
