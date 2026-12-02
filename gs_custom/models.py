"""
Greenspoon-only models, kept apart from upstream Horilla apps.
"""

from django.db import models


class DepartmentDeputy(models.Model):
    """
    An employee who can view leave data for a whole department, the way a
    reporting manager sees their team. Viewing only: approving and editing
    stay with real managers and HR (see gs_custom.deputies).

    Plain models.Model rather than HorillaModel so it stays out of
    horilla_audit and its company/created_by plumbing.
    """

    employee = models.ForeignKey(
        "employee.Employee",
        on_delete=models.CASCADE,
        related_name="deputy_departments",
    )
    department = models.ForeignKey(
        "base.Department",
        on_delete=models.CASCADE,
        related_name="deputies",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("employee", "department")

    def __str__(self):
        return f"{self.employee} → {self.department}"


class PasswordResetAttempt(models.Model):
    """
    One request to the password reset pages, kept so gs_custom.reset_limits
    can count recent requests across gunicorn workers (each worker has its
    own memory, so an in-process counter would not hold).
    """

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # The address as typed, lowercased; kept for unknown addresses too.
    username = models.CharField(max_length=254)
    user = models.ForeignKey(
        "auth.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    ip = models.CharField(max_length=45, blank=True)
    sent = models.BooleanField(default=False)
    # Empty when allowed, else which limit refused it.
    refused = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.username} {self.refused or 'ok'}"
