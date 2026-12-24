from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.db import models


class User(AbstractUser):
    """Global user account for the OpenGRC application."""

    pass


class Organization(models.Model):
    """A tenant organization in OpenGRC."""

    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Membership(models.Model):
    """Connects a global user to an organization with a specific role."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        PROJECT_MANAGER = "project_manager", "Project Manager"
        AUDITOR = "auditor", "Auditor"
        VIEWER = "viewer", "Viewer"
        BUSINESS_USER = "business_user", "Business User"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        LEAVER = "LEAVER", "Leaver"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="memberships",
    )
    role = models.CharField(
        max_length=30,
        choices=Role.choices,
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "organization"],
                name="unique_user_organization_membership",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.organization} ({self.role})"


class MembershipStatusHistory(models.Model):
    """Audit trail for membership status changes."""

    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="status_history",
    )
    old_status = models.CharField(
        max_length=10,
        choices=Membership.Status.choices,
    )
    new_status = models.CharField(
        max_length=10,
        choices=Membership.Status.choices,
    )
    changed_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="status_changes_made",
    )
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.membership} | "
            f"{self.old_status} → {self.new_status}"
        )


class MembershipRoleHistory(models.Model):
    """Audit trail for membership role changes."""

    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="role_history",
    )
    old_role = models.CharField(
        max_length=30,
        choices=Membership.Role.choices,
    )
    new_role = models.CharField(
        max_length=30,
        choices=Membership.Role.choices,
    )
    changed_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="role_changes_made",
    )
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.membership} | {self.old_role} → {self.new_role}"
