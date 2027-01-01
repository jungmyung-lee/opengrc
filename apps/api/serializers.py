from collections.abc import Mapping

from rest_framework import serializers

from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
)
from apps.audits.models import Project, ProjectAssignment, ProjectType


class ProjectTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectType
        fields = (
            "id",
            "name",
            "labels",
            "rating_scales",
            "testing_rounds",
            "custom_field_defs",
        )
        read_only_fields = ("id",)

    def to_internal_value(self, data):
        # Reject unknown input fields instead of silently ignoring them.
        if isinstance(data, Mapping):
            allowed_fields = {
                "name",
                "labels",
                "rating_scales",
                "testing_rounds",
                "custom_field_defs",
            }

            unknown_fields = set(data.keys()) - allowed_fields

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class ProjectSerializer(serializers.ModelSerializer):
    project_type = serializers.PrimaryKeyRelatedField(queryset=ProjectType.objects.all())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        request = self.context.get("request")
        membership = getattr(request, "membership", None)

        if membership is not None:
            self.fields["project_type"].queryset = ProjectType.objects.filter(
                organization_id=membership.organization_id
            )
        else:
            self.fields["project_type"].queryset = ProjectType.objects.none()

    project_type_name = serializers.CharField(
        source="project_type.name",
        read_only=True,
    )
    created_by_membership_id = serializers.IntegerField(
        source="created_by_id",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Project
        fields = (
            "id",
            "name",
            "project_type",
            "project_type_name",
            "status",
            "period_start",
            "period_end",
            "custom_fields",
            "created_by_membership_id",
            "created_at",
        )
        read_only_fields = (
            "id",
            "project_type_name",
            "created_by_membership_id",
            "created_at",
        )

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            allowed_fields = {
                "name",
                "project_type",
                "status",
                "period_start",
                "period_end",
                "custom_fields",
            }

            unknown_fields = set(data.keys()) - allowed_fields

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class ProjectAssignmentSerializer(serializers.ModelSerializer):
    membership_id = serializers.IntegerField(read_only=True)
    member_username = serializers.CharField(
        source="membership.user.username",
        read_only=True,
    )
    member_role = serializers.CharField(
        source="membership.role",
        read_only=True,
    )
    assigned_by_membership_id = serializers.IntegerField(
        source="assigned_by_id",
        read_only=True,
        allow_null=True,
    )
    assigned_by_username = serializers.CharField(
        source="assigned_by.user.username",
        read_only=True,
        allow_null=True,
    )
    revoked_by_membership_id = serializers.IntegerField(
        source="revoked_by_id",
        read_only=True,
        allow_null=True,
    )
    revoked_by_username = serializers.CharField(
        source="revoked_by.user.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = ProjectAssignment
        fields = (
            "id",
            "membership_id",
            "member_username",
            "member_role",
            "assigned_by_membership_id",
            "assigned_by_username",
            "created_at",
            "revoked_at",
            "revoked_by_membership_id",
            "revoked_by_username",
            "revocation_reason",
        )
        read_only_fields = fields


class ProjectAssignmentCreateSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField(min_value=1)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data.keys()) - {"membership_id"}

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class ProjectAssignmentRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data.keys()) - {"reason"}

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class MembershipSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    organization_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    name = serializers.SerializerMethodField()
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Membership
        fields = (
            "id",
            "user_id",
            "organization_id",
            "username",
            "name",
            "email",
            "role",
            "status",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_name(self, obj):
        full_name = obj.user.get_full_name().strip()
        return full_name or obj.user.username


class MembershipRoleUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Membership.Role.choices)
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data.keys()) - {"role", "reason"}

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class MembershipStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Membership.Status.choices)
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data.keys()) - {"status", "reason"}

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class MembershipRehireSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data.keys()) - {"reason"}

            if unknown_fields:
                raise serializers.ValidationError(
                    {"non_field_errors": [f"Unknown fields: {', '.join(sorted(unknown_fields))}"]}
                )

        return super().to_internal_value(data)


class MembershipRoleHistorySerializer(serializers.ModelSerializer):
    changed_by_username = serializers.CharField(
        source="changed_by.user.username",
        read_only=True,
    )

    class Meta:
        model = MembershipRoleHistory
        fields = (
            "old_role",
            "new_role",
            "changed_by_username",
            "reason",
            "created_at",
        )


class MembershipStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_username = serializers.CharField(
        source="changed_by.user.username",
        read_only=True,
    )

    class Meta:
        model = MembershipStatusHistory
        fields = (
            "old_status",
            "new_status",
            "changed_by_username",
            "reason",
            "created_at",
        )
