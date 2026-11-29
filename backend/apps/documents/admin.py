from django.contrib import admin

from .models import Attachment, AuditLog, Document, Routing


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0
    readonly_fields = ("original_name", "size", "sha256", "version", "uploaded_at")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("tracking_number", "title", "status", "category", "confidentiality", "current_office")
    list_filter = ("status", "category", "confidentiality")
    search_fields = ("tracking_number", "title", "submitter_name", "submitter_email")
    readonly_fields = ("tracking_number", "verification_hash")
    inlines = [AttachmentInline]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "actor", "document", "to_status")
    list_filter = ("action",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Routing)
