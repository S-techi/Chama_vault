from django.contrib import admin

from . import models

for m in (models.User, models.GroupSettings, models.Contribution, models.MerryGoRoundCycle, models.Loan,
          models.LoanGuarantor, models.WelfareCampaign, models.Proposal, models.MeetingMinute,
          models.MpesaTransaction):
    admin.site.register(m)


@admin.register(models.AuditLog)
class AuditAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "actor_label", "action", "entity", "entity_id")
    readonly_fields = [f.name for f in models.AuditLog._meta.fields]

    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
