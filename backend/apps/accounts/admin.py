from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class StaffUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("DocumentTrack", {"fields": ("role", "office", "campus")}),)
    list_display = ("username", "get_full_name", "role", "office", "is_active")
    list_filter = ("role", "is_active", "office")
