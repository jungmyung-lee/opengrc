from django.db import models
from django.utils import timezone

from ai.enums import AIFeature, AIRunStatus, SuggestionState
from apps.accounts.models import Membership, Organization
from apps.audits.models import Project


class AIRun(models.Model):
    """Log of every AI feature invocation.

    Organization and actor columns are foreign keys. ``requested_by`` points
    to the requester's Membership (not User) so attribution is scoped to one
    organization. ``project`` is an optional link to the audit project the run
    belongs to and must match the run organization when provided. Every read
    must still be scoped by the caller to the active organization and
    assignment.
    """

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="ai_runs",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_runs",
    )
    feature = models.CharField(max_length=40, choices=AIFeature.choices)
    requested_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="requested_ai_runs",
    )
    status = models.CharField(
        max_length=20, choices=AIRunStatus.choices, default=AIRunStatus.QUEUED
    )
    model = models.CharField(max_length=120, blank=True, default="")
    prompt_version = models.CharField(max_length=64, blank=True, default="")
    input_hash = models.CharField(max_length=64, blank=True, default="")
    raw_output = models.TextField(blank=True, default="")
    error = models.TextField(blank=True, default="")
    latency_ms = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["organization", "feature"]),
            models.Index(fields=["organization", "project"]),
        ]

    def __str__(self) -> str:
        return f"{self.feature} #{self.pk} ({self.status})"


class AISuggestion(models.Model):
    run = models.ForeignKey(AIRun, on_delete=models.CASCADE, related_name="suggestions")
    kind = models.CharField(max_length=40)
    payload = models.JSONField(help_text="The AI-proposed payload; never overwritten by edits.")
    edited_payload = models.JSONField(null=True, blank=True)
    edited_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="edited_ai_suggestions",
    )
    edited_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(
        max_length=20, choices=SuggestionState.choices, default=SuggestionState.PROPOSED
    )
    decided_by = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decided_ai_suggestions",
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.kind} suggestion #{self.pk} ({self.state})"
