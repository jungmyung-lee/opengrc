from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import Membership, Organization


class ProjectType(models.Model):
    """Organization-specific configuration for audit projects."""

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="project_types",
    )
    name = models.CharField(max_length=255)

    labels = models.JSONField()
    rating_scales = models.JSONField()
    testing_rounds = models.JSONField()
    custom_field_defs = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                name="uniq_project_type_org_name",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.organization.name})"


class Project(models.Model):
    """An audit project belonging to an organization."""

    class Status(models.TextChoices):
        PLANNING = "planning", "Planning"
        FIELDWORK = "fieldwork", "Fieldwork"
        REPORTING = "reporting", "Reporting"
        CLOSED = "closed", "Closed"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="projects",
    )

    project_type = models.ForeignKey(
        ProjectType,
        on_delete=models.PROTECT,
        related_name="projects",
    )

    name = models.CharField(max_length=255)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PLANNING,
    )

    period_start = models.DateField(
        null=True,
        blank=True,
    )

    period_end = models.DateField(
        null=True,
        blank=True,
    )

    custom_fields = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="created_projects",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        """Validate relationships that must stay within one organization."""
        super().clean()

        errors = {}

        if self.organization_id and self.project_type_id:
            project_type_org_id = (
                ProjectType.objects.filter(pk=self.project_type_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            if project_type_org_id is not None and project_type_org_id != self.organization_id:
                errors["project_type"] = "Project type must belong to the same organization."

        if self.organization_id and self.created_by_id:
            creator_org_id = (
                Membership.objects.filter(pk=self.created_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            if creator_org_id is not None and creator_org_id != self.organization_id:
                errors["created_by"] = "Project creator must belong to the same organization."

        if self.period_start and self.period_end and self.period_end < self.period_start:
            errors["period_end"] = "Project end date cannot be earlier than its start date."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class ProjectAssignment(models.Model):
    """Assign an organization member to an audit project."""

    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="assignments",
    )

    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="project_assignments",
    )

    assigned_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="project_assignments_made",
        null=True,
        blank=True,
    )

    revoked_at = models.DateTimeField(null=True, blank=True)

    revoked_by = models.ForeignKey(
        "accounts.Membership",
        on_delete=models.PROTECT,
        related_name="project_assignments_revoked",
        null=True,
        blank=True,
    )

    revocation_reason = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "membership"],
                condition=models.Q(revoked_at__isnull=True),
                name="uniq_active_project_assignment_project_member",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if self.project_id and self.membership_id:
            project_org_id = (
                Project.objects.filter(pk=self.project_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            membership_org_id = (
                Membership.objects.filter(pk=self.membership_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            if (
                project_org_id is not None
                and membership_org_id is not None
                and project_org_id != membership_org_id
            ):
                errors["membership"] = "Assigned member must belong to the project's organization."

        if self.project_id and self.revoked_by_id:
            project_org_id = (
                Project.objects.filter(pk=self.project_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            revoker_org_id = (
                Membership.objects.filter(pk=self.revoked_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            if (
                project_org_id is not None
                and revoker_org_id is not None
                and project_org_id != revoker_org_id
            ):
                errors["revoked_by"] = "Revoking member must belong to the project's organization."

        if self.project_id and self.assigned_by_id:
            project_org_id = (
                Project.objects.filter(pk=self.project_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            assigner_org_id = (
                Membership.objects.filter(pk=self.assigned_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )

            if (
                project_org_id is not None
                and assigner_org_id is not None
                and project_org_id != assigner_org_id
            ):
                errors["assigned_by"] = (
                    "Assigning member must belong to the project's organization."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.membership} assigned to {self.project}"
