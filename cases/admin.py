from django.contrib import admin

from .models import Case, Materialization, ValidatedImage


class MaterializationInline(admin.TabularInline):
    model = Materialization
    extra = 0
    can_delete = False
    readonly_fields = [f.name for f in Materialization._meta.fields]


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ("subject_id", "status", "image", "created_at")
    list_filter = ("status",)
    search_fields = ("subject_id",)
    readonly_fields = ("pins_sha", "created_at")
    inlines = [MaterializationInline]
    actions = ["approve_antigens"]

    @admin.action(description="Approve antigen list (scientist gate)")
    def approve_antigens(self, request, queryset):
        # The human gate. A week-long pause between two jobs is a row in a
        # table, not a workflow engine.
        n = queryset.filter(status=Case.Status.ANTIGENS_READY).update(
            status=Case.Status.APPROVED
        )
        self.message_user(request, f"{n} approved")


@admin.register(ValidatedImage)
class ValidatedImageAdmin(admin.ModelAdmin):
    list_display = ("git_sha", "digest", "validated_at", "approved_by")

    def has_change_permission(self, request, obj=None):
        return False  # append-only: a validated image is evidence, not config


@admin.register(Materialization)
class MaterializationAdmin(admin.ModelAdmin):
    list_display = ("case", "asset", "fingerprint", "status", "started_at", "finished_at")
    list_filter = ("asset", "status")
    search_fields = ("case__subject_id", "fingerprint")
