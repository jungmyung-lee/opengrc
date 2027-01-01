from collections.abc import Iterable

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from ai.enums import AIFeature, SuggestionKind
from apps.accounts.models import Membership, Organization

AI_0002 = "0002_aisuggestion_edited_at_aisuggestion_edited_by_id_and_more"
AI_0003 = "0003_ai_foreign_keys"


def _migrate_ai(target: str):
    executor = MigrationExecutor(connection)
    executor.migrate([("ai", target)])
    return executor.loader.project_state([("ai", target)]).apps


def _migrate_ai_back_to_latest():
    executor = MigrationExecutor(connection)
    executor.migrate([("ai", AI_0003)])


def _make_user(username: str, *, pk: int):
    return get_user_model().objects.create_user(
        pk=pk,
        username=username,
        password="test-password-123",
    )


def _make_membership(user, organization, *, pk: int, role=Membership.Role.AUDITOR):
    return Membership.objects.create(
        pk=pk,
        user=user,
        organization=organization,
        role=role,
    )


def _create_legacy_runs(old_apps, rows: Iterable[dict]):
    AIRun = old_apps.get_model("ai", "AIRun")
    return [AIRun.objects.create(**row) for row in rows]


@pytest.mark.django_db(transaction=True)
def test_ai_fk_migration_reconciles_legacy_user_ids_and_suggestion_actors():
    old_apps = _migrate_ai(AI_0002)
    try:
        org1 = Organization.objects.create(name="Legacy Org One")
        org2 = Organization.objects.create(name="Legacy Org Two")
        user_requester = _make_user("legacy-requester", pk=1)
        user_other = _make_user("legacy-other", pk=2)
        _make_user("legacy-unused-1", pk=3)
        _make_user("legacy-unused-2", pk=4)
        user_with_different_membership_id = _make_user("legacy-editor", pk=5)

        membership_other = _make_membership(user_other, org1, pk=1)
        membership_requester_org1 = _make_membership(user_requester, org1, pk=2)
        membership_requester_org2 = _make_membership(user_requester, org2, pk=3)
        membership_editor = _make_membership(user_with_different_membership_id, org1, pk=4)

        assert membership_other.pk == user_requester.pk
        assert membership_editor.pk != user_with_different_membership_id.pk

        runs = _create_legacy_runs(
            old_apps,
            [
                {
                    "organization_id": org1.pk,
                    "requested_by_id": user_requester.pk,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": org2.pk,
                    "requested_by_id": user_requester.pk,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": 999_999,
                    "requested_by_id": user_with_different_membership_id.pk,
                    "feature": AIFeature.ISSUE_WRITER,
                },
            ],
        )
        AISuggestion = old_apps.get_model("ai", "AISuggestion")
        AISuggestion.objects.create(
            run=runs[0],
            kind=SuggestionKind.ISSUE_DRAFT,
            payload={"title": "Legacy"},
            edited_by_id=user_with_different_membership_id.pk,
            decided_by_id=membership_requester_org1.pk,
        )
        _migrate_ai(AI_0003)

        from ai.models import AIRun
        from ai.models import AISuggestion as CurrentSuggestion

        migrated_runs = list(AIRun.objects.order_by("pk"))
        assert len(migrated_runs) == 3
        assert migrated_runs[0].organization_id == org1.pk
        assert migrated_runs[0].requested_by_id == membership_requester_org1.pk
        assert migrated_runs[1].organization_id == org2.pk
        assert migrated_runs[1].requested_by_id == membership_requester_org2.pk
        assert migrated_runs[2].organization_id == org1.pk
        assert migrated_runs[2].requested_by_id == membership_editor.pk

        suggestion = CurrentSuggestion.objects.get()
        assert suggestion.edited_by_id == membership_editor.pk
        assert suggestion.decided_by_id == membership_requester_org1.pk
    finally:
        _migrate_ai_back_to_latest()


@pytest.mark.django_db(transaction=True)
def test_ai_fk_migration_drops_unresolvable_runs_and_nulls_bad_actors():
    old_apps = _migrate_ai(AI_0002)
    try:
        org1 = Organization.objects.create(name="Legacy Org A")
        org2 = Organization.objects.create(name="Legacy Org B")
        user1 = _make_user("legacy-ambiguous-a", pk=1)
        user2 = _make_user("legacy-ambiguous-b", pk=2)

        membership1 = _make_membership(user1, org1, pk=1)
        _make_membership(user2, org1, pk=2)
        membership3 = _make_membership(user1, org2, pk=3)
        _make_membership(user2, org2, pk=4)
        assert membership3.pk > get_user_model().objects.order_by("-pk").first().pk

        runs = _create_legacy_runs(
            old_apps,
            [
                {
                    "organization_id": 999_999,
                    "requested_by_id": membership3.pk,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": 999_999,
                    "requested_by_id": user1.pk,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": org1.pk,
                    "requested_by_id": membership3.pk,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": org1.pk,
                    "requested_by_id": 888_888,
                    "feature": AIFeature.TEST_STEP_DRAFTER,
                },
                {
                    "organization_id": org1.pk,
                    "requested_by_id": user1.pk,
                    "feature": AIFeature.ISSUE_WRITER,
                },
            ],
        )
        AISuggestion = old_apps.get_model("ai", "AISuggestion")
        dropped_suggestion = AISuggestion.objects.create(
            run=runs[1],
            kind=SuggestionKind.ISSUE_DRAFT,
            payload={"title": "Dropped"},
        )
        kept_suggestion = AISuggestion.objects.create(
            run=runs[4],
            kind=SuggestionKind.ISSUE_DRAFT,
            payload={"title": "Kept"},
            edited_by_id=membership1.pk,
            decided_by_id=999_999,
        )
        _migrate_ai(AI_0003)

        from ai.models import AIRun
        from ai.models import AISuggestion as CurrentSuggestion

        migrated = list(AIRun.objects.order_by("pk"))
        assert [run.pk for run in migrated] == [runs[0].pk, runs[4].pk]
        assert migrated[0].organization_id == org2.pk
        assert migrated[0].requested_by_id == membership3.pk
        assert migrated[1].organization_id == org1.pk
        assert migrated[1].requested_by_id == membership1.pk

        assert not CurrentSuggestion.objects.filter(pk=dropped_suggestion.pk).exists()
        suggestion = CurrentSuggestion.objects.get(pk=kept_suggestion.pk)
        assert suggestion.edited_by_id == membership1.pk
        assert suggestion.decided_by_id is None
    finally:
        _migrate_ai_back_to_latest()
