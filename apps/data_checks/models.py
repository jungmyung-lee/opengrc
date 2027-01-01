"""Stored CSV uploads, data check runs and their flagged records (see docs/erd.dbml).

Nothing here is deleted by the application: an upload that is replaced stays as history, and a
run keeps pointing at the exact files it read. A flagged record is a candidate for the auditor
to look at, never a finding.
"""

from django.db import models
from django.utils import timezone

from apps.accounts.models import Membership
from apps.audits.models import Project
from apps.data_checks.enums import CheckType, Dataset


class DataUpload(models.Model):
    """One uploaded CSV file of a project. A rejected upload keeps its errors but no file."""

    class Status(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="data_uploads")
    dataset = models.CharField(max_length=30, choices=[(d.value, d.value) for d in Dataset])
    original_name = models.CharField(max_length=255)
    # Relative to the upload root (see services.upload_root). Empty for a rejected upload.
    file_path = models.CharField(max_length=500, blank=True, default="")
    sha256 = models.CharField(max_length=64)
    row_count = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    # The first problems found, each with row and column; the total is kept as issue_count.
    validation_errors = models.JSONField(null=True, blank=True)
    issue_count = models.PositiveIntegerField(default=0)
    ignored_columns = models.JSONField(default=list, blank=True)
    uploaded_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="data_uploads"
    )
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-uploaded_at", "-id"]
        indexes = [models.Index(fields=["project", "dataset", "status", "-uploaded_at"])]

    def __str__(self):
        return f"{self.dataset} upload {self.pk} ({self.status})"


class DataCheckRun(models.Model):
    """One run of one check over the newest accepted files of a project."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="data_check_runs")
    check_type = models.CharField(max_length=40, choices=[(c.value, c.value) for c in CheckType])
    params = models.JSONField(default=dict)
    input_hash = models.CharField(max_length=64)
    flagged_count = models.PositiveIntegerField(default=0)
    started_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="data_check_runs"
    )
    started_at = models.DateTimeField(default=timezone.now)
    inputs = models.ManyToManyField(
        DataUpload, through="DataCheckRunInput", related_name="data_check_runs"
    )

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["project", "check_type", "-started_at"])]

    def __str__(self):
        return f"{self.check_type} run {self.pk}"


class DataCheckRunInput(models.Model):
    """Which uploads a run read. Together they are what ``input_hash`` is made from."""

    run = models.ForeignKey(DataCheckRun, on_delete=models.CASCADE, related_name="run_inputs")
    upload = models.ForeignKey(DataUpload, on_delete=models.PROTECT, related_name="run_inputs")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "upload"], name="uniq_data_run_input"),
        ]


class FlaggedRecord(models.Model):
    """A row of an uploaded file that a check wants an auditor to look at."""

    run = models.ForeignKey(DataCheckRun, on_delete=models.CASCADE, related_name="flagged_records")
    upload = models.ForeignKey(DataUpload, on_delete=models.PROTECT, related_name="flagged_records")
    # As in a spreadsheet: the header is row 1.
    row_number = models.PositiveIntegerField()
    record_key = models.CharField(max_length=255)
    reason = models.TextField()
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["run_id", "row_number", "id"]
        indexes = [models.Index(fields=["run", "row_number"])]

    def __str__(self):
        return f"{self.record_key} (row {self.row_number})"
