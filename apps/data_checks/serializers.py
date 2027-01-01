"""JSON shapes of the Data tab API (see docs/data-checks-api.md)."""

from rest_framework import serializers

from apps.data_checks.models import DataCheckRun, DataUpload, FlaggedRecord


def _member(membership):
    return {"membership_id": membership.pk, "username": membership.user.get_username()}


class DataUploadSerializer(serializers.ModelSerializer):
    uploaded_by = serializers.SerializerMethodField()

    class Meta:
        model = DataUpload
        fields = [
            "id",
            "project_id",
            "dataset",
            "original_name",
            "status",
            "row_count",
            "sha256",
            "validation_errors",
            "issue_count",
            "ignored_columns",
            "uploaded_by",
            "uploaded_at",
        ]
        read_only_fields = fields

    def get_uploaded_by(self, upload):
        return _member(upload.uploaded_by)


class DataCheckRunSerializer(serializers.ModelSerializer):
    check = serializers.CharField(source="check_type", read_only=True)
    started_by = serializers.SerializerMethodField()
    inputs = serializers.SerializerMethodField()

    class Meta:
        model = DataCheckRun
        fields = [
            "id",
            "project_id",
            "check",
            "params",
            "input_hash",
            "flagged_count",
            "inputs",
            "started_by",
            "started_at",
        ]
        read_only_fields = fields

    def get_started_by(self, run):
        return _member(run.started_by)

    def get_inputs(self, run):
        return [
            {
                "upload_id": item.upload_id,
                "dataset": item.upload.dataset,
                "original_name": item.upload.original_name,
                "sha256": item.upload.sha256,
            }
            for item in sorted(run.run_inputs.all(), key=lambda item: item.upload.dataset)
        ]


class FlaggedRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = FlaggedRecord
        fields = ["id", "run_id", "upload_id", "row_number", "record_key", "reason", "details"]
        read_only_fields = fields
