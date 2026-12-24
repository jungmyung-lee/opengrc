from collections.abc import Callable
from typing import Any

from django_q.tasks import async_task
from pydantic import BaseModel

from ai.client import AIClient
from ai.embeddings import Embedder
from ai.enums import AIFeature
from ai.services import (
    AIResult,
    check_action,
    check_evidence,
    draft_issue,
    draft_report_summary,
    draft_risks_and_controls,
    draft_test_steps,
    find_similar_past_issues,
)

_STRUCTURED_SERVICES: dict[
    AIFeature,
    Callable[..., AIResult],
] = {
    AIFeature.RISK_CONTROL_DRAFTER: draft_risks_and_controls,
    AIFeature.TEST_STEP_DRAFTER: draft_test_steps,
    AIFeature.EVIDENCE_CHECKER: check_evidence,
    AIFeature.ISSUE_WRITER: draft_issue,
    AIFeature.ACTION_CHECKER: check_action,
    AIFeature.REPORT_SUMMARY_WRITER: draft_report_summary,
}


def _serialize_result(feature: AIFeature, result: AIResult) -> dict[str, Any]:
    return {
        "feature": feature.value,
        "run_id": result.run.pk if result.run is not None else None,
        "status": result.run.status if result.run is not None else None,
        "payload": result.payload,
        "warnings": result.warnings,
        "suggestion_ids": [suggestion.pk for suggestion in result.suggestions],
    }


def enqueue_ai_feature(
    feature: AIFeature | str,
    data: BaseModel | dict[str, Any],
    *,
    organization_id: int,
    requested_by_id: int,
    project_id: int | None = None,
) -> str:
    """Queue one AI feature call on the django-q2 cluster.

    Permission checks belong to the caller. The organization id is passed as
    plain data because the worker has no request.
    """
    parsed_feature = AIFeature(feature)
    payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
    return async_task(
        "ai.tasks.run_ai_feature",
        parsed_feature.value,
        payload,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        task_name=f"ai.{parsed_feature.value}",
    )


def run_ai_feature(
    feature: AIFeature | str,
    data: BaseModel | dict[str, Any],
    *,
    organization_id: int,
    requested_by_id: int,
    project_id: int | None = None,
    client: AIClient | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Worker entry point for one queued AI feature call.

    The run and its proposed suggestions are persisted and the task returns a
    JSON-serialisable summary for the run log; nothing becomes domain data
    until a human accepts the suggestions.
    """
    parsed_feature = AIFeature(feature)
    raw_data = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
    if parsed_feature == AIFeature.SIMILAR_PAST_ISSUES:
        result = find_similar_past_issues(
            raw_data,
            embedder=embedder,
            organization_id=organization_id,
            requested_by_id=requested_by_id,
            project_id=project_id,
            persist=True,
        )
    else:
        service = _STRUCTURED_SERVICES[parsed_feature]
        result = service(
            raw_data,
            client=client,
            organization_id=organization_id,
            requested_by_id=requested_by_id,
            project_id=project_id,
            persist=True,
        )
    return _serialize_result(parsed_feature, result)
