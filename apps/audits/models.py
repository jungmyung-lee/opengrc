import uuid
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import Membership, Organization


def evidence_upload_path(instance, filename):
    """Generate a server-controlled UUID path for stored evidence files."""
    ext = PurePosixPath(filename).suffix.lower()
    if ext not in {".txt", ".csv", ".docx", ".pdf", ".png", ".jpg", ".jpeg"}:
        ext = ""

    org_id = "unknown"
    project_id = "unknown"
    if instance.sample_id:
        ids = (
            Sample.objects.filter(pk=instance.sample_id)
            .values_list(
                "control_test__control__project__organization_id",
                "control_test__control__project_id",
            )
            .first()
        )
        if ids is not None:
            org_id, project_id = ids

    return f"evidence/org_{org_id}/proj_{project_id}/{uuid.uuid4().hex}{ext}"


def _extract_rating_scale(rating_scales, *keys):
    """Return the configured ordered list for a risk rating scale, or None."""
    if not isinstance(rating_scales, dict):
        return None
    for key in keys:
        scale = rating_scales.get(key)
        if isinstance(scale, list) and scale:
            return scale
    return None


def _extract_testing_round_keys(testing_rounds):
    """Extract valid round keys from ProjectType.testing_rounds when structured."""
    if not isinstance(testing_rounds, list) or not testing_rounds:
        return None

    keys = set()
    for item in testing_rounds:
        if isinstance(item, str) and item.strip():
            keys.add(item.strip())
        elif isinstance(item, dict):
            key = item.get("key") or item.get("id") or item.get("name")
            if isinstance(key, str) and key.strip():
                keys.add(key.strip())
    return keys or None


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


class Objective(models.Model):
    """An audit objective belonging to a project."""

    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="objectives",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.title


class Risk(models.Model):
    """A risk associated with an audit objective."""

    objective = models.ForeignKey(
        Objective,
        on_delete=models.PROTECT,
        related_name="risks",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    inherent_rating = models.IntegerField(null=True, blank=True)
    residual_rating = models.IntegerField(null=True, blank=True)
    created_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="created_risks",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        errors = {}

        if self.objective_id:
            obj_info = (
                Objective.objects.filter(pk=self.objective_id)
                .values_list(
                    "project__organization_id",
                    "project__project_type__rating_scales",
                )
                .first()
            )
            if obj_info is not None:
                org_id, rating_scales = obj_info

                if self.created_by_id:
                    creator_org_id = (
                        Membership.objects.filter(pk=self.created_by_id)
                        .values_list("organization_id", flat=True)
                        .first()
                    )
                    if creator_org_id is not None and creator_org_id != org_id:
                        errors["created_by"] = "Risk creator must belong to the same organization."

                for field_name, scale_keys in (
                    ("inherent_rating", ("inherent_risk", "inherent")),
                    ("residual_rating", ("residual_risk", "residual")),
                ):
                    value = getattr(self, field_name)
                    if value is None:
                        continue
                    if isinstance(value, bool) or not isinstance(value, int):
                        errors[field_name] = "Rating must be an integer."
                        continue
                    scale = _extract_rating_scale(rating_scales, *scale_keys)
                    if scale is None:
                        errors[field_name] = (
                            f"No rating scale is configured for {field_name} on this project type."
                        )
                    elif not (0 <= value < len(scale)):
                        errors[field_name] = (
                            f"Rating must be between 0 and {len(scale) - 1} for this project type."
                        )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title


class Control(models.Model):
    """A control belonging to an audit project."""

    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="controls",
    )
    reference = models.CharField(max_length=100, blank=True, default="")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    control_type = models.CharField(max_length=100, blank=True, default="")
    frequency = models.CharField(max_length=100, blank=True, default="")
    owner = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="owned_controls",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="created_controls",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    risks = models.ManyToManyField(
        Risk,
        through="RiskControl",
        related_name="controls",
    )

    def clean(self):
        super().clean()
        errors = {}

        if self.project_id:
            org_id = (
                Project.objects.filter(pk=self.project_id)
                .values_list("organization_id", flat=True)
                .first()
            )
            if org_id is not None:
                for field_name, label in (
                    ("owner", "Control owner"),
                    ("created_by", "Control creator"),
                ):
                    membership_id = getattr(self, f"{field_name}_id")
                    if membership_id:
                        member_org_id = (
                            Membership.objects.filter(pk=membership_id)
                            .values_list("organization_id", flat=True)
                            .first()
                        )
                        if member_org_id is not None and member_org_id != org_id:
                            errors[field_name] = (
                                f"{label} must belong to the project's organization."
                            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title


class RiskControl(models.Model):
    """Explicit link model associating a Risk and Control in the same project."""

    risk = models.ForeignKey(
        Risk,
        on_delete=models.PROTECT,
        related_name="risk_controls",
    )
    control = models.ForeignKey(
        Control,
        on_delete=models.PROTECT,
        related_name="risk_controls",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["risk", "control"],
                name="uniq_risk_control",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.risk_id and self.control_id:
            risk_project_id = (
                Risk.objects.filter(pk=self.risk_id)
                .values_list("objective__project_id", flat=True)
                .first()
            )
            control_project_id = (
                Control.objects.filter(pk=self.control_id)
                .values_list("project_id", flat=True)
                .first()
            )
            if (
                risk_project_id is not None
                and control_project_id is not None
                and risk_project_id != control_project_id
            ):
                errors["control"] = "Risk and Control must belong to the same project."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Risk {self.risk_id} <-> Control {self.control_id}"


class ControlTest(models.Model):
    """A test execution record for a control."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_PROGRESS = "in_progress", "In Progress"
        SUBMITTED = "submitted", "Submitted"
        SIGNED_OFF = "signed_off", "Signed Off"
        RETURNED = "returned", "Returned"

    EDITABLE_STATUSES = frozenset({Status.DRAFT, Status.IN_PROGRESS})

    control = models.ForeignKey(
        Control,
        on_delete=models.PROTECT,
        related_name="control_tests",
    )
    round = models.CharField(max_length=100, blank=True, default="")
    test_steps = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    conclusion = models.TextField(blank=True, default="")
    performed_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="performed_control_tests",
        null=True,
        blank=True,
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_editable(self):
        return self.status in self.EDITABLE_STATUSES

    def clean(self):
        super().clean()
        errors = {}

        if not isinstance(self.test_steps, list):
            errors["test_steps"] = "Test steps must be a JSON list."

        if self.control_id:
            control_info = (
                Control.objects.filter(pk=self.control_id)
                .values_list(
                    "project__organization_id",
                    "project__project_type__testing_rounds",
                )
                .first()
            )
            if control_info is not None:
                org_id, testing_rounds = control_info

                if self.performed_by_id:
                    performer_org_id = (
                        Membership.objects.filter(pk=self.performed_by_id)
                        .values_list("organization_id", flat=True)
                        .first()
                    )
                    if performer_org_id is not None and performer_org_id != org_id:
                        errors["performed_by"] = (
                            "Test performer must belong to the project's organization."
                        )

                if self.round:
                    valid_keys = _extract_testing_round_keys(testing_rounds)
                    if valid_keys is not None and self.round not in valid_keys:
                        errors["round"] = (
                            "Testing round must match one of the project type's configured rounds."
                        )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Test #{self.pk} for Control {self.control_id} ({self.status})"


class TestSignoff(models.Model):
    """Sign-off review record for a submitted control test."""

    __test__ = False

    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned"

    control_test = models.ForeignKey(
        ControlTest,
        on_delete=models.PROTECT,
        related_name="signoffs",
    )
    signed_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="test_signoffs",
    )
    decision = models.CharField(
        max_length=20,
        choices=Decision.choices,
    )
    comment = models.TextField(blank=True, default="")
    signed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-signed_at", "-pk"]

    def clean(self):
        super().clean()
        errors = {}

        if self.control_test_id and self.signed_by_id:
            test_info = (
                ControlTest.objects.filter(pk=self.control_test_id)
                .values_list(
                    "control__project__organization_id",
                    "performed_by_id",
                )
                .first()
            )
            signer_org_id = (
                Membership.objects.filter(pk=self.signed_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )
            if test_info is not None:
                test_org_id, performed_by_id = test_info
                if signer_org_id is not None and signer_org_id != test_org_id:
                    errors["signed_by"] = "Signer must belong to the project's organization."
                if performed_by_id is None:
                    errors["control_test"] = (
                        "Cannot sign off a control test without a recorded performer."
                    )
                elif performed_by_id == self.signed_by_id:
                    errors["signed_by"] = "Users cannot sign off their own work."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Signoff #{self.pk} on Test {self.control_test_id} ({self.decision})"


class Sample(models.Model):
    """A tested sample item belonging to a control test."""

    class Source(models.TextChoices):
        FLAGGED = "flagged", "Flagged"
        RANDOM = "random", "Random"
        MANUAL = "manual", "Manual"

    class Result(models.TextChoices):
        NOT_TESTED = "not_tested", "Not Tested"
        PASS = "pass", "Pass"
        EXCEPTION = "exception", "Exception"

    control_test = models.ForeignKey(
        ControlTest,
        on_delete=models.PROTECT,
        related_name="samples",
    )
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
    )
    random_seed = models.IntegerField(null=True, blank=True)
    reference = models.CharField(max_length=255, blank=True, default="")
    record_snapshot = models.JSONField(null=True, blank=True)
    result = models.CharField(
        max_length=20,
        choices=Result.choices,
        default=Result.NOT_TESTED,
    )
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="created_samples",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(source="random", random_seed__isnull=False)
                    | (~models.Q(source="random") & models.Q(random_seed__isnull=True))
                ),
                name="chk_sample_random_seed_matches_source",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.source == self.Source.RANDOM and self.random_seed is None:
            errors["random_seed"] = "A random seed is required when source is random."
        elif self.source != self.Source.RANDOM and self.random_seed is not None:
            errors["random_seed"] = "Random seed must be null unless source is random."

        if self.control_test_id and self.created_by_id:
            test_org_id = (
                ControlTest.objects.filter(pk=self.control_test_id)
                .values_list("control__project__organization_id", flat=True)
                .first()
            )
            creator_org_id = (
                Membership.objects.filter(pk=self.created_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )
            if (
                test_org_id is not None
                and creator_org_id is not None
                and test_org_id != creator_org_id
            ):
                errors["created_by"] = "Sample creator must belong to the project's organization."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Sample #{self.pk} ({self.source})"


class Evidence(models.Model):
    """Evidence file metadata attached to a control test sample."""

    class Readability(models.TextChoices):
        MACHINE_READABLE = "machine_readable", "Machine Readable"
        MANUAL_REVIEW_ONLY = "manual_review_only", "Manual Review Only"

    sample = models.ForeignKey(
        Sample,
        on_delete=models.PROTECT,
        related_name="evidence",
    )
    file = models.FileField(
        upload_to=evidence_upload_path,
        max_length=255,
    )
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=150, blank=True, default="")
    size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    readability = models.CharField(
        max_length=30,
        choices=Readability.choices,
    )
    extracted_text = models.TextField(blank=True, default="")
    uploaded_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="uploaded_evidence",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        errors = {}

        if self.size_bytes is not None and self.size_bytes < 0:
            errors["size_bytes"] = "File size cannot be negative."

        if self.sample_id and self.uploaded_by_id:
            sample_org_id = (
                Sample.objects.filter(pk=self.sample_id)
                .values_list("control_test__control__project__organization_id", flat=True)
                .first()
            )
            uploader_org_id = (
                Membership.objects.filter(pk=self.uploaded_by_id)
                .values_list("organization_id", flat=True)
                .first()
            )
            if (
                sample_org_id is not None
                and uploader_org_id is not None
                and sample_org_id != uploader_org_id
            ):
                errors["uploaded_by"] = (
                    "Evidence uploader must belong to the project's organization."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Evidence #{self.pk}: {self.original_name}"
