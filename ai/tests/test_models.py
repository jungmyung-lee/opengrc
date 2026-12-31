import pytest
from django.contrib.auth import get_user_model

from ai.client import AISchemaError
from ai.enums import AIFeature, AIRunStatus, SuggestionKind, SuggestionState
from ai.models import AIRun, AISuggestion
from ai.prompts import prompt_version
from ai.services import decide_suggestion, draft_test_steps, edit_suggestion
from ai.tests.helpers import FakeAIClient, make_membership, make_organization, make_project


@pytest.mark.django_db
def test_airun_and_suggestion_defaults_and_str():
    organization = make_organization()
    requester = make_membership(organization)
    project = make_project(organization, created_by=requester)
    run = AIRun.objects.create(
        organization=organization,
        project=project,
        feature=AIFeature.TEST_STEP_DRAFTER,
        requested_by=requester,
    )
    assert run.status == AIRunStatus.QUEUED
    assert run.model == ""
    assert run.organization == organization
    assert run.project == project
    assert run.project_id == project.pk
    assert run.requested_by == requester
    assert AIRun.objects.count() == 1
    assert str(run).startswith("test_step_drafter #")

    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.TEST_STEP, payload={"steps": ["a"]}
    )
    assert suggestion.state == SuggestionState.PROPOSED
    assert str(suggestion).startswith("test_step suggestion #")
    assert list(run.suggestions.all()) == [suggestion]


@pytest.mark.django_db
def test_decide_suggestion_accepts_and_rejects():
    organization = make_organization()
    requester = make_membership(organization)
    first_decider = make_membership(organization)
    second_decider = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        feature=AIFeature.TEST_STEP_DRAFTER,
        requested_by=requester,
    )
    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.TEST_STEP, payload={"steps": ["a"]}
    )
    accepted = decide_suggestion(suggestion, state="accepted", decided_by_id=first_decider.pk)
    assert accepted.state == SuggestionState.ACCEPTED
    assert accepted.decided_by_id == first_decider.pk
    assert accepted.decided_by == first_decider
    assert accepted.decided_at is not None

    rejected = decide_suggestion(
        suggestion.pk,
        state=SuggestionState.REJECTED,
        decided_by_id=second_decider.pk,
    )
    assert rejected.state == SuggestionState.REJECTED
    assert rejected.decided_by_id == second_decider.pk

    with pytest.raises(ValueError):
        decide_suggestion(suggestion, state="proposed", decided_by_id=second_decider.pk)


@pytest.mark.django_db
def test_edit_suggestion_keeps_original_and_records_editor():
    organization = make_organization()
    requester = make_membership(organization)
    editor = make_membership(organization)
    run = AIRun.objects.create(
        organization=organization,
        feature=AIFeature.ISSUE_WRITER,
        requested_by=requester,
    )
    original = {"title": "AI title", "description": "AI text"}
    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.ISSUE_DRAFT, payload=original
    )
    edited = edit_suggestion(suggestion, {"title": "Human title"}, edited_by_id=editor.pk)
    assert edited.payload == original
    assert edited.edited_payload == {"title": "Human title"}
    assert edited.edited_by_id == editor.pk
    assert edited.edited_by == editor
    assert edited.edited_at is not None
    assert edited.state == SuggestionState.PROPOSED
    decide_suggestion(edited, state="accepted", decided_by_id=editor.pk)
    with pytest.raises(ValueError):
        edit_suggestion(edited, {"title": "Too late"}, edited_by_id=editor.pk)


@pytest.mark.django_db
def test_service_persists_successful_run_and_suggestion():
    organization = make_organization()
    requester = make_membership(organization)
    project = make_project(organization, created_by=requester)
    response = {
        "steps": ["Select payments and compare the approval date with the paid date."],
        "attributes": [
            {
                "name": "Approval before payment",
                "description": "Payment approved before release.",
                "how_to_check": "Compare paid date with approved date for each sampled payment.",
                "must_have": True,
            }
        ],
    }
    client = FakeAIClient([response])
    result = draft_test_steps(
        {
            "control": {"reference": "C-04", "title": "Three-way match"},
            "labels": {"control": "Control"},
        },
        client=client,
        organization_id=organization.pk,
        requested_by_id=requester.pk,
        project_id=project.pk,
    )
    run = AIRun.objects.get()
    assert run.status == AIRunStatus.SUCCEEDED
    assert run.organization_id == organization.pk
    assert run.organization == organization
    assert run.project_id == project.pk
    assert run.project == project
    assert run.requested_by_id == requester.pk
    assert run.requested_by == requester
    assert run.model == "fake-groq-model"
    assert run.prompt_version == prompt_version(AIFeature.TEST_STEP_DRAFTER)
    assert len(run.input_hash) == 64
    assert run.raw_output
    assert run.latency_ms is not None
    suggestion = AISuggestion.objects.get()
    assert suggestion.run == run
    assert suggestion.kind == SuggestionKind.TEST_STEP
    assert suggestion.payload == result.payload
    assert result.suggestions == [suggestion]


@pytest.mark.django_db
def test_service_persists_failed_run_and_does_not_create_suggestion():
    organization = make_organization()
    requester = make_membership(organization)
    client = FakeAIClient(["not json", "still not json"])
    with pytest.raises(AISchemaError):
        draft_test_steps(
            {
                "control": {"reference": "C-04", "title": "Three-way match"},
            },
            client=client,
            organization_id=organization.pk,
            requested_by_id=requester.pk,
        )
    run = AIRun.objects.get()
    assert run.status == AIRunStatus.FAILED
    assert run.error
    assert run.raw_output == "still not json"
    assert AISuggestion.objects.count() == 0
    assert len(client.calls) == 2


def test_service_requires_ids_when_persisting():
    client = FakeAIClient([])
    with pytest.raises(ValueError):
        draft_test_steps({"control": {"title": "Three-way match"}}, client=client, persist=True)


@pytest.mark.django_db
def test_service_rejects_user_id_as_requested_by():
    organization = make_organization()
    make_membership(organization)
    unrelated_user = get_user_model().objects.create_user(
        username="not-a-membership-service",
        password="test-password-123",
    )

    with pytest.raises(ValueError, match="Membership ID"):
        draft_test_steps(
            {"control": {"title": "Three-way match"}},
            client=FakeAIClient([]),
            organization_id=organization.pk,
            requested_by_id=unrelated_user.pk,
        )
    assert AIRun.objects.count() == 0


@pytest.mark.django_db
def test_service_rejects_project_from_other_organization():
    organization = make_organization()
    requester = make_membership(organization)
    other_organization = make_organization("Other AI Test Organization")
    other_project = make_project(other_organization)

    with pytest.raises(
        ValueError, match="project_id must be a Project ID belonging to organization_id"
    ):
        draft_test_steps(
            {"control": {"title": "Three-way match"}},
            client=FakeAIClient([]),
            organization_id=organization.pk,
            requested_by_id=requester.pk,
            project_id=other_project.pk,
        )
    assert AIRun.objects.count() == 0


@pytest.mark.django_db
def test_edit_and_decide_suggestion_reject_cross_org_membership():
    organization = make_organization()
    requester = make_membership(organization)
    other_organization = make_organization("Other AI Test Organization")
    outsider = make_membership(other_organization)
    run = AIRun.objects.create(
        organization=organization,
        feature=AIFeature.ISSUE_WRITER,
        requested_by=requester,
    )
    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.ISSUE_DRAFT, payload={"title": "AI title"}
    )

    with pytest.raises(ValueError, match="belonging to organization_id"):
        edit_suggestion(suggestion, {"title": "Nope"}, edited_by_id=outsider.pk)
    with pytest.raises(ValueError, match="belonging to organization_id"):
        decide_suggestion(suggestion, state="accepted", decided_by_id=outsider.pk)

    suggestion.refresh_from_db()
    assert suggestion.edited_by_id is None
    assert suggestion.edited_payload is None
    assert suggestion.decided_by_id is None
    assert suggestion.state == SuggestionState.PROPOSED
