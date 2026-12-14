from django.contrib import admin

from .models import CellProfile, CellReport, ReportActivity, ReportPartnership, SoulWon


class ActivityInline(admin.TabularInline):
    model = ReportActivity
    extra = 0


class PartnershipInline(admin.TabularInline):
    model = ReportPartnership
    extra = 0


class SoulInline(admin.TabularInline):
    model = SoulWon
    extra = 0


@admin.register(CellReport)
class CellReportAdmin(admin.ModelAdmin):
    list_display = ("cell", "date", "meeting_type", "total_attendance", "status")
    list_filter = ("status", "cell")
    inlines = [ActivityInline, PartnershipInline, SoulInline]


admin.site.register(CellProfile)
