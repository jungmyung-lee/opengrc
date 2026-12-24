import pytest

from ai.client import AISchemaError
from ai.enums import AIFeature, AIRunStatus, SuggestionKind, SuggestionState
from ai.models import AIRun, AISuggestion
from ai.prompts import prompt_version
from ai.services import decide_suggestion, draft_test_steps, edit_suggestion
from ai.tests.helpers import FakeAIClient


@pytest.mark.django_db
def test_airun_and_suggestion_defaults_and_str():
    run = AIRun.objects.create(
        organization_id=1,
        project_id=2,
        feature=AIFeature.TEST_STEP_DRAFTER,
        requested_by_id=3,
    )
    assert run.status == AIRunStatus.QUEUED
    assert run.model == ""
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
    run = AIRun.objects.create(
        organization_id=1,
        feature=AIFeature.TEST_STEP_DRAFTER,
        requested_by_id=3,
    )
    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.TEST_STEP, payload={"steps": ["a"]}
    )
    accepted = decide_suggestion(suggestion, state="accepted", decided_by_id=9)
    assert accepted.state == SuggestionState.ACCEPTED
    assert accepted.decided_by_id == 9
    assert accepted.decided_at is not None

    rejected = decide_suggestion(suggestion.pk, state=SuggestionState.REJECTED, decided_by_id=10)
    assert rejected.state == SuggestionState.REJECTED

    with pytest.raises(ValueError):
        decide_suggestion(suggestion, state="proposed", decided_by_id=10)


@pytest.mark.django_db
def test_edit_suggestion_keeps_original_and_records_editor():
    run = AIRun.objects.create(
        organization_id=1,
        feature=AIFeature.ISSUE_WRITER,
        requested_by_id=3,
    )
    original = {"title": "AI title", "description": "AI text"}
    suggestion = AISuggestion.objects.create(
        run=run, kind=SuggestionKind.ISSUE_DRAFT, payload=original
    )
    edited = edit_suggestion(suggestion, {"title": "Human title"}, edited_by_id=9)
    assert edited.payload == original
    assert edited.edited_payload == {"title": "Human title"}
    assert edited.edited_by_id == 9
    assert edited.edited_at is not None
    assert edited.state == SuggestionState.PROPOSED
    decide_suggestion(edited, state="accepted", decided_by_id=9)
    with pytest.raises(ValueError):
        edit_suggestion(edited, {"title": "Too late"}, edited_by_id=9)


@pytest.mark.django_db
def test_service_persists_successful_run_and_suggestion():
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
        organization_id=7,
        requested_by_id=2,
        project_id=5,
    )
    run = AIRun.objects.get()
    assert run.status == AIRunStatus.SUCCEEDED
    assert run.organization_id == 7
    assert run.project_id == 5
    assert run.requested_by_id == 2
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
    client = FakeAIClient(["not json", "still not json"])
    with pytest.raises(AISchemaError):
        draft_test_steps(
            {
                "control": {"reference": "C-04", "title": "Three-way match"},
            },
            client=client,
            organization_id=7,
            requested_by_id=2,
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
