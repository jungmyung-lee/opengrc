import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from ai.enums import AIFeature, SuggestionKind
from ai.models import AIRun, AISuggestion
from ai.tests.helpers import make_membership, make_organization


@pytest.mark.django_db
def test_ai_run_uses_foreign_keys_and_related_names():
    organization = make_organization()
    requester = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        requested_by=requester,
        feature=AIFeature.TEST_STEP_DRAFTER,
    )

    assert run.organization == organization
    assert run.organization_id == organization.pk
    assert run.requested_by == requester
    assert run.requested_by_id == requester.pk
    assert list(organization.ai_runs.all()) == [run]
    assert list(requester.requested_ai_runs.all()) == [run]


@pytest.mark.django_db
def test_ai_suggestion_actor_foreign_keys_are_nullable_and_linked():
    organization = make_organization()
    requester = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        requested_by=requester,
        feature=AIFeature.ISSUE_WRITER,
    )
    suggestion = AISuggestion.objects.create(
        run=run,
        kind=SuggestionKind.ISSUE_DRAFT,
        payload={"title": "AI"},
    )

    assert suggestion.edited_by is None
    assert suggestion.edited_by_id is None
    assert suggestion.decided_by is None
    assert suggestion.decided_by_id is None

    editor = make_membership(organization)
    decider = make_membership(organization)
    suggestion.edited_by = editor
    suggestion.decided_by = decider
    suggestion.save(update_fields=["edited_by", "decided_by"])

    assert suggestion.edited_by_id == editor.pk
    assert suggestion.decided_by_id == decider.pk
    assert list(editor.edited_ai_suggestions.all()) == [suggestion]
    assert list(decider.decided_ai_suggestions.all()) == [suggestion]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("field", ["organization_id", "requested_by_id"])
def test_ai_run_rejects_missing_foreign_key_targets(field):
    organization = make_organization()
    requester = make_membership(organization)
    values = {
        "organization_id": organization.pk,
        "requested_by_id": requester.pk,
        "feature": AIFeature.TEST_STEP_DRAFTER,
    }
    values[field] = 999_999

    with pytest.raises(IntegrityError):
        AIRun.objects.create(**values)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("field", ["edited_by_id", "decided_by_id"])
def test_ai_suggestion_rejects_missing_actor_foreign_key_targets(field):
    organization = make_organization()
    requester = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        requested_by=requester,
        feature=AIFeature.ISSUE_WRITER,
    )
    values = {
        "run": run,
        "kind": SuggestionKind.ISSUE_DRAFT,
        "payload": {"title": "AI"},
        field: 999_999,
    }

    with pytest.raises(IntegrityError):
        AISuggestion.objects.create(**values)


@pytest.mark.django_db
def test_ai_run_protects_organization_and_requester_from_deletion():
    organization = make_organization()
    requester = make_membership(organization)
    AIRun.objects.create(
        organization=organization,
        requested_by=requester,
        feature=AIFeature.TEST_STEP_DRAFTER,
    )

    with pytest.raises(ProtectedError):
        organization.delete()
    with pytest.raises(ProtectedError):
        requester.delete()


@pytest.mark.django_db
def test_ai_suggestion_protects_editor_and_decider_from_deletion():
    organization = make_organization()
    requester = make_membership(organization)
    editor = make_membership(organization)
    decider = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        requested_by=requester,
        feature=AIFeature.ISSUE_WRITER,
    )
    AISuggestion.objects.create(
        run=run,
        kind=SuggestionKind.ISSUE_DRAFT,
        payload={"title": "AI"},
        edited_by=editor,
        decided_by=decider,
    )

    with pytest.raises(ProtectedError):
        editor.delete()
    with pytest.raises(ProtectedError):
        decider.delete()
