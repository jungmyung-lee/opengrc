import json

import pytest

from ai.enums import AIFeature, AIRunStatus
from ai.models import AIRun, AISuggestion
from ai.schemas import RiskControlInput
from ai.tasks import enqueue_ai_feature, run_ai_feature
from ai.tests.helpers import DeterministicEmbedder, FakeAIClient


def test_enqueue_ai_feature_sends_plain_data_and_org_ids(monkeypatch):
    calls: list[tuple] = []

    def fake_async_task(*args, **kwargs):
        calls.append((args, kwargs))
        return "task-id"

    monkeypatch.setattr("ai.tasks.async_task", fake_async_task)
    data = RiskControlInput.model_validate({"objectives": [{"title": "Payments valid"}]})
    task_id = enqueue_ai_feature(
        AIFeature.RISK_CONTROL_DRAFTER,
        data,
        organization_id=7,
        requested_by_id=11,
        project_id=3,
    )
    assert task_id == "task-id"
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[0:2] == ("ai.tasks.run_ai_feature", "risk_control_drafter")
    assert args[2] == {
        "project_name": "",
        "objectives": [{"title": "Payments valid", "description": ""}],
        "labels": {},
        "rating_scales": {},
    }
    assert kwargs == {
        "organization_id": 7,
        "requested_by_id": 11,
        "project_id": 3,
        "task_name": "ai.risk_control_drafter",
    }


def test_enqueue_ai_feature_rejects_unknown_feature():
    with pytest.raises(ValueError):
        enqueue_ai_feature("not_a_feature", {}, organization_id=1, requested_by_id=2)


@pytest.mark.django_db
def test_run_ai_feature_persists_run_and_suggestions():
    client = FakeAIClient(
        [
            {
                "risks": [
                    {
                        "objective_title": "Payments valid",
                        "title": "Duplicate payments",
                        "description": "Same invoice paid twice.",
                        "controls": [
                            {"title": "Duplicate check", "description": "Blocks repeats."}
                        ],
                    }
                ]
            }
        ]
    )
    summary = run_ai_feature(
        "risk_control_drafter",
        {"objectives": [{"title": "Payments valid"}]},
        organization_id=7,
        requested_by_id=11,
        project_id=3,
        client=client,
    )
    run = AIRun.objects.get(pk=summary["run_id"])
    assert run.organization_id == 7
    assert run.project_id == 3
    assert run.requested_by_id == 11
    assert run.status == AIRunStatus.SUCCEEDED
    assert summary["feature"] == "risk_control_drafter"
    assert summary["status"] == AIRunStatus.SUCCEEDED
    assert summary["warnings"] == []
    assert summary["payload"]["risks"][0]["title"] == "Duplicate payments"
    assert summary["suggestion_ids"] == list(
        AISuggestion.objects.filter(run=run).values_list("pk", flat=True)
    )
    assert len(summary["suggestion_ids"]) == 2
    json.dumps(summary)


@pytest.mark.django_db
def test_run_ai_feature_dispatches_similar_past_issues_to_embedder():
    embedder = DeterministicEmbedder(
        {
            "duplicate payment": [1.0, 0.0],
            "old duplicate": [1.0, 0.0],
        }
    )
    summary = run_ai_feature(
        AIFeature.SIMILAR_PAST_ISSUES,
        {
            "query": "duplicate payment",
            "candidates": [{"issue_id": 5, "title": "old duplicate"}],
        },
        organization_id=7,
        requested_by_id=11,
        embedder=embedder,
    )
    run = AIRun.objects.get(pk=summary["run_id"])
    assert run.feature == AIFeature.SIMILAR_PAST_ISSUES
    assert run.model == embedder.model_name
    assert run.status == AIRunStatus.SUCCEEDED
    assert summary["payload"]["matches"][0]["issue_id"] == 5
    assert summary["suggestion_ids"] == []


def test_run_ai_feature_rejects_unknown_feature():
    with pytest.raises(ValueError):
        run_ai_feature("not_a_feature", {}, organization_id=1, requested_by_id=2)
