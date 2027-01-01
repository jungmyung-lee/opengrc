from collections.abc import Mapping

from rest_framework import serializers

from apps.accounts.models import Membership
from apps.audits.models import (
    Control,
    ControlTest,
    Evidence,
    Objective,
    Risk,
    RiskControl,
    Sample,
    TestSignoff,
)


def _reject_unknown_fields(data, allowed_fields):
    if isinstance(data, Mapping):
        unknown_fields = set(data.keys()) - allowed_fields
        if unknown_fields:
            raise serializers.ValidationError(
                {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
            )


class ObjectiveSerializer(serializers.ModelSerializer):
    class Meta:
        model = Objective
        fields = (
            "id",
            "project_id",
            "title",
            "description",
            "position",
        )
        read_only_fields = ("id", "project_id")

    def to_internal_value(self, data):
        _reject_unknown_fields(data, {"title", "description", "position"})
        return super().to_internal_value(data)


class RiskSerializer(serializers.ModelSerializer):
    objective = serializers.PrimaryKeyRelatedField(queryset=Objective.objects.none())
    created_by_membership_id = serializers.IntegerField(
        source="created_by_id",
        read_only=True,
        allow_null=True,
    )
    control_ids = serializers.SerializerMethodField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_id = self.context.get("project_id")
        if project_id is not None:
            self.fields["objective"].queryset = Objective.objects.filter(project_id=project_id)

    class Meta:
        model = Risk
        fields = (
            "id",
            "objective",
            "title",
            "description",
            "inherent_rating",
            "residual_rating",
            "control_ids",
            "created_by_membership_id",
            "created_at",
        )
        read_only_fields = (
            "id",
            "control_ids",
            "created_by_membership_id",
            "created_at",
        )

    def get_control_ids(self, obj):
        return [link.control_id for link in obj.risk_controls.all()]

    def to_internal_value(self, data):
        _reject_unknown_fields(
            data,
            {"objective", "title", "description", "inherent_rating", "residual_rating"},
        )
        return super().to_internal_value(data)


class ControlSerializer(serializers.ModelSerializer):
    owner = serializers.PrimaryKeyRelatedField(
        queryset=Membership.objects.none(),
        required=False,
        allow_null=True,
    )
    owner_username = serializers.CharField(
        source="owner.user.username",
        read_only=True,
        allow_null=True,
    )
    created_by_membership_id = serializers.IntegerField(
        source="created_by_id",
        read_only=True,
        allow_null=True,
    )
    risk_ids = serializers.SerializerMethodField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        organization_id = self.context.get("organization_id")
        if organization_id is not None:
            self.fields["owner"].queryset = Membership.objects.filter(
                organization_id=organization_id,
                status=Membership.Status.ACTIVE,
            )

    class Meta:
        model = Control
        fields = (
            "id",
            "project_id",
            "reference",
            "title",
            "description",
            "control_type",
            "frequency",
            "owner",
            "owner_username",
            "risk_ids",
            "created_by_membership_id",
            "created_at",
        )
        read_only_fields = (
            "id",
            "project_id",
            "owner_username",
            "risk_ids",
            "created_by_membership_id",
            "created_at",
        )

    def get_risk_ids(self, obj):
        return [link.risk_id for link in obj.risk_controls.all()]

    def to_internal_value(self, data):
        _reject_unknown_fields(
            data,
            {"reference", "title", "description", "control_type", "frequency", "owner"},
        )
        return super().to_internal_value(data)


class RiskControlSerializer(serializers.ModelSerializer):
    risk = serializers.PrimaryKeyRelatedField(queryset=Risk.objects.none())
    control = serializers.PrimaryKeyRelatedField(queryset=Control.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_id = self.context.get("project_id")
        if project_id is not None:
            self.fields["risk"].queryset = Risk.objects.filter(objective__project_id=project_id)
            self.fields["control"].queryset = Control.objects.filter(project_id=project_id)

    class Meta:
        model = RiskControl
        fields = (
            "id",
            "risk",
            "control",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def to_internal_value(self, data):
        _reject_unknown_fields(data, {"risk", "control"})
        return super().to_internal_value(data)


class ControlTestSerializer(serializers.ModelSerializer):
    control = serializers.PrimaryKeyRelatedField(queryset=Control.objects.none())
    performed_by_membership_id = serializers.IntegerField(
        source="performed_by_id",
        read_only=True,
        allow_null=True,
    )
    performed_by_username = serializers.CharField(
        source="performed_by.user.username",
        read_only=True,
        allow_null=True,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_id = self.context.get("project_id")
        if project_id is not None:
            self.fields["control"].queryset = Control.objects.filter(project_id=project_id)

    class Meta:
        model = ControlTest
        fields = (
            "id",
            "control",
            "round",
            "test_steps",
            "status",
            "conclusion",
            "performed_by_membership_id",
            "performed_by_username",
            "submitted_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "status",
            "performed_by_membership_id",
            "performed_by_username",
            "submitted_at",
            "created_at",
        )

    def to_internal_value(self, data):
        allowed = {"round", "test_steps", "conclusion"}
        if not self.partial:
            allowed.add("control")
        _reject_unknown_fields(data, allowed)
        return super().to_internal_value(data)


class SampleSerializer(serializers.ModelSerializer):
    control_test_id = serializers.IntegerField(read_only=True)
    created_by_membership_id = serializers.IntegerField(
        source="created_by_id",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Sample
        fields = (
            "id",
            "control_test_id",
            "source",
            "random_seed",
            "reference",
            "record_snapshot",
            "result",
            "notes",
            "created_by_membership_id",
            "created_at",
        )
        read_only_fields = (
            "id",
            "control_test_id",
            "created_by_membership_id",
            "created_at",
        )

    def to_internal_value(self, data):
        _reject_unknown_fields(
            data,
            {"source", "random_seed", "reference", "record_snapshot", "result", "notes"},
        )
        return super().to_internal_value(data)


class EvidenceUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def to_internal_value(self, data):
        _reject_unknown_fields(data, {"file"})
        return super().to_internal_value(data)


class EvidenceSerializer(serializers.ModelSerializer):
    """Metadata-only serializer. Never exposes storage paths or URLs."""

    sample_id = serializers.IntegerField(read_only=True)
    uploaded_by_membership_id = serializers.IntegerField(
        source="uploaded_by_id",
        read_only=True,
    )
    uploaded_by_username = serializers.CharField(
        source="uploaded_by.user.username",
        read_only=True,
    )

    class Meta:
        model = Evidence
        fields = (
            "id",
            "sample_id",
            "original_name",
            "content_type",
            "size_bytes",
            "sha256",
            "readability",
            "extracted_text",
            "uploaded_by_membership_id",
            "uploaded_by_username",
            "uploaded_at",
        )
        read_only_fields = fields


class TestSignoffSerializer(serializers.ModelSerializer):
    control_test_id = serializers.IntegerField(read_only=True)
    signed_by_membership_id = serializers.IntegerField(
        source="signed_by_id",
        read_only=True,
    )
    signed_by_username = serializers.CharField(
        source="signed_by.user.username",
        read_only=True,
    )

    class Meta:
        model = TestSignoff
        fields = (
            "id",
            "control_test_id",
            "decision",
            "comment",
            "signed_by_membership_id",
            "signed_by_username",
            "signed_at",
        )
        read_only_fields = (
            "id",
            "control_test_id",
            "signed_by_membership_id",
            "signed_by_username",
            "signed_at",
        )

    def to_internal_value(self, data):
        _reject_unknown_fields(data, {"decision", "comment"})
        return super().to_internal_value(data)
