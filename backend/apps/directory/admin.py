from django.contrib import admin

from .models import Office


@admin.register(Office)
class OfficeAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "level", "parent", "is_active", "validated")
    list_filter = ("level", "is_active", "validated")
    search_fields = ("name", "code")
