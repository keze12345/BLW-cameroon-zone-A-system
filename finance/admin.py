from django.contrib import admin
from .models import AuditLog, Category, Period, Transaction

admin.site.register([Category, Period])


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("date", "category", "amount", "status", "recorded_by")
    list_filter = ("status", "category")
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("at", "user", "action", "model", "object_id")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

from .models import FinanceSetup  # noqa: E402
admin.site.register(FinanceSetup)

from .models import CountSheet  # noqa: E402
admin.site.register(CountSheet)
