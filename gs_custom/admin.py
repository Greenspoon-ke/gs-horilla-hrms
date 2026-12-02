from django.contrib import admin

from .models import DepartmentDeputy, PasswordResetAttempt


@admin.register(DepartmentDeputy)
class DepartmentDeputyAdmin(admin.ModelAdmin):
    list_display = ("employee", "department", "is_active")
    list_filter = ("department", "is_active")


@admin.register(PasswordResetAttempt)
class PasswordResetAttemptAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username", "ip", "sent", "refused")
    list_filter = ("sent", "refused")
    search_fields = ("username", "ip")
