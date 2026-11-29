from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    SUPER_ADMIN = "super_admin", "Super Administrator"
    ADMIN = "admin", "Administrator"
    RECEIVING_OFFICER = "receiving_officer", "Receiving Officer"
    REGISTRAR = "registrar", "Registrar"
    OFFICE_PERSONNEL = "office_personnel", "Office Personnel"
    APPROVING_OFFICER = "approving_officer", "Approving Officer"


ADMIN_ROLES = {Role.SUPER_ADMIN, Role.ADMIN}


class User(AbstractUser):
    """Internal staff only. Public submitters never get an account (SRS slide 4)."""
    role = models.CharField(max_length=32, choices=Role.choices, default=Role.OFFICE_PERSONNEL)
    office = models.ForeignKey("directory.Office", null=True, blank=True, on_delete=models.PROTECT, related_name="staff")
    campus = models.CharField(max_length=100, blank=True)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = Role.SUPER_ADMIN
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self):
        return self.role in ADMIN_ROLES
