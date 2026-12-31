from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from django.utils import timezone
from pydantic import BaseModel

from ai.client import (
    AIClient,
    AIInputError,
    SafetyCheckError,
    generate_structured,
    get_client,
)
from ai.embeddings import (
    Embedder,
    get_embedder,
    rank_similar_issues,
)
from ai.enums import AIFeature, AIRunStatus, SuggestionKind, SuggestionState
from ai.models import AIRun, AISuggestion
from ai.prompts import action as action_prompts
from ai.prompts import evidence as evidence_prompts
from ai.prompts import issue as issue_prompts
from ai.prompts import prompt_version
from ai.prompts import report as report_prompts
from ai.prompts import risk_control as risk_control_prompts
from ai.prompts import test_step as test_step_prompts
from ai.safety import (
    clean_risk_control_draft,
    compute_issue_facts,
    hash_input,
    normalize_evidence_draft,
    normalize_severity_rank,
    verify_action_quotes,
    verify_issue_numbers,
    verify_report_summary,
)
from ai.schemas import (
    ActionCheckDraft,
    ActionCheckerInput,
    EvidenceCheckDraft,
    EvidenceCheckerInput,
    IssueDraftContent,
    IssueWriterInput,
    ReportSummaryDraft,
    ReportSummaryInput,
    RiskControlDraft,
    RiskControlInput,
    SchemaModel,
    SimilarIssuesResult,
    SimilarPastIssuesInput,
    TestStepDraft,
    TestStepInput,
)
from apps.accounts.models import Membership
from apps.audits.models import Project


@dataclass
class AIResult:
    payload: dict[str, Any]
    run: AIRun | None = None
    suggestions: list[AISuggestion] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _coerce(schema: type[BaseModel], data: BaseModel | dict[str, Any]) -> Any:
    if isinstance(data, schema):
        return data
    return schema.model_validate(data)


def _require_persist_ids(
    persist: bool, organization_id: int | None, requested_by_id: int | None
) -> None:
    if persist and (organization_id is None or requested_by_id is None):
        raise ValueError(
            "organization_id and requested_by_id (Membership ID) are required when persist=True."
        )


def _validate_membership_in_organization(
    *, organization_id: int | None, membership_id: int | None, field_name: str
) -> None:
    if organization_id is None or membership_id is None:
        raise ValueError(f"organization_id and {field_name} (Membership ID) are required.")
    if not Membership.objects.filter(
        pk=membership_id,
        organization_id=organization_id,
    ).exists():
        raise ValueError(
            f"{field_name} must be a Membership ID belonging to organization_id, not a User ID."
        )


def validate_requested_by_membership(
    *, organization_id: int | None, requested_by_id: int | None
) -> None:
    """Ensure the AI requester is a Membership in the target organization.

    ``requested_by_id`` is an ``accounts.Membership`` primary key, never an
    ``accounts.User`` primary key, because attribution must be organization
    specific.
    """
    _validate_membership_in_organization(
        organization_id=organization_id,
        membership_id=requested_by_id,
        field_name="requested_by_id",
    )


def _validate_project_id(*, organization_id: int, project_id: int | None) -> None:
    if project_id is None:
        return
    if not Project.objects.filter(pk=project_id, organization_id=organization_id).exists():
        raise ValueError("project_id must be a Project ID belonging to organization_id.")


def _validate_suggestion_actor(
    *, suggestion: AISuggestion, membership_id: int | None, field_name: str
) -> None:
    _validate_membership_in_organization(
        organization_id=suggestion.run.organization_id,
        membership_id=membership_id,
        field_name=field_name,
    )


def _begin_run(
    feature: AIFeature,
    input_data: BaseModel | dict[str, Any],
    *,
    model: str,
    prompt_version_value: str,
    organization_id: int | None,
    requested_by_id: int | None,
    project_id: int | None,
    persist: bool,
) -> AIRun | None:
    if not persist:
        return None
    validate_requested_by_membership(
        organization_id=organization_id,
        requested_by_id=requested_by_id,
    )
    assert organization_id is not None
    _validate_project_id(organization_id=organization_id, project_id=project_id)
    return AIRun.objects.create(
        organization_id=organization_id,
        project_id=project_id,
        feature=feature,
        requested_by_id=requested_by_id,
        status=AIRunStatus.QUEUED,
        model=model,
        prompt_version=prompt_version_value,
        input_hash=hash_input(input_data),
    )


def _fail_run(run: AIRun | None, exc: Exception, started: float, raw_output: str = "") -> None:
    if run is None:
        return
    run.status = AIRunStatus.FAILED
    run.error = str(exc)
    run.raw_output = raw_output
    run.latency_ms = max(0, int(round((perf_counter() - started) * 1000)))
    run.save(update_fields=["status", "error", "raw_output", "latency_ms"])


def _succeed_run(run: AIRun | None, raw_output: str, started: float) -> None:
    if run is None:
        return
    run.status = AIRunStatus.SUCCEEDED
    run.raw_output = raw_output
    run.latency_ms = max(0, int(round((perf_counter() - started) * 1000)))
    run.save(update_fields=["status", "raw_output", "latency_ms"])


def _save_suggestions(
    run: AIRun | None, specs: list[tuple[str, dict[str, Any]]]
) -> list[AISuggestion]:
    if run is None:
        return []
    return [
        AISuggestion.objects.create(run=run, kind=kind, payload=payload) for kind, payload in specs
    ]


def _run_structured(
    feature: AIFeature,
    input_data: BaseModel,
    messages: list[dict[str, str]],
    schema: type[SchemaModel],
    *,
    post_validate: Callable[[Any], tuple[Any, list[str]]] | None,
    build_result: Callable[[Any, list[str]], tuple[dict[str, Any], list[tuple[str, dict]]]],
    client: AIClient | None,
    organization_id: int | None,
    requested_by_id: int | None,
    project_id: int | None,
    persist: bool,
) -> AIResult:
    _require_persist_ids(persist, organization_id, requested_by_id)
    client = client or get_client()
    run = _begin_run(
        feature,
        input_data,
        model=client.model,
        prompt_version_value=prompt_version(feature),
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )
    started = perf_counter()
    try:
        parsed, raw, warnings = generate_structured(
            client, messages, schema, post_validate=post_validate
        )
        payload, suggestion_specs = build_result(parsed, warnings)
    except Exception as exc:
        _fail_run(run, exc, started, getattr(exc, "raw_output", ""))
        raise
    _succeed_run(run, raw, started)
    suggestions = _save_suggestions(run, suggestion_specs)
    return AIResult(payload=payload, run=run, suggestions=suggestions, warnings=warnings)


def draft_risks_and_controls(
    data: RiskControlInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(RiskControlInput, data)
    messages = risk_control_prompts.build_messages(parsed_input)

    def post_validate(draft: RiskControlDraft) -> tuple[RiskControlDraft, list[str]]:
        return clean_risk_control_draft(draft, parsed_input)

    def build_result(
        draft: RiskControlDraft, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        specs: list[tuple[str, dict]] = []
        for risk in draft.risks:
            specs.append((SuggestionKind.RISK, risk.model_dump(mode="json", exclude={"controls"})))
            for control in risk.controls:
                control_payload = control.model_dump(mode="json")
                control_payload["risk_title"] = risk.title
                control_payload["objective_title"] = risk.objective_title
                specs.append((SuggestionKind.CONTROL, control_payload))
        return draft.model_dump(mode="json"), specs

    return _run_structured(
        AIFeature.RISK_CONTROL_DRAFTER,
        parsed_input,
        messages,
        RiskControlDraft,
        post_validate=post_validate,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def draft_test_steps(
    data: TestStepInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(TestStepInput, data)
    messages = test_step_prompts.build_messages(parsed_input)

    def build_result(
        draft: TestStepDraft, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        payload = draft.model_dump(mode="json")
        return payload, [(SuggestionKind.TEST_STEP, payload)]

    return _run_structured(
        AIFeature.TEST_STEP_DRAFTER,
        parsed_input,
        messages,
        TestStepDraft,
        post_validate=None,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def check_evidence(
    data: EvidenceCheckerInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(EvidenceCheckerInput, data)
    machine_readable = [
        item
        for item in parsed_input.evidence
        if item.readability == "machine_readable" and item.text.strip()
    ]
    if not machine_readable:
        raise AIInputError("No machine-readable evidence text was supplied.")
    messages = evidence_prompts.build_messages(parsed_input.attributes, machine_readable)

    def post_validate(draft: EvidenceCheckDraft) -> tuple[EvidenceCheckDraft, list[str]]:
        return normalize_evidence_draft(
            draft, parsed_input.attributes, [item.text for item in machine_readable]
        )

    def build_result(
        draft: EvidenceCheckDraft, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        payload = {
            "checks": [check.model_dump(mode="json") for check in draft.checks],
            "exceptions": [
                check.attribute for check in draft.checks if check.status == "exception"
            ],
            "summary": draft.summary,
        }
        return payload, [(SuggestionKind.EVIDENCE_CHECK, payload)]

    return _run_structured(
        AIFeature.EVIDENCE_CHECKER,
        parsed_input,
        messages,
        EvidenceCheckDraft,
        post_validate=post_validate,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def draft_issue(
    data: IssueWriterInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(IssueWriterInput, data)
    facts = compute_issue_facts(parsed_input)
    messages = issue_prompts.build_messages(parsed_input, facts)

    def post_validate(draft: IssueDraftContent) -> tuple[IssueDraftContent, list[str]]:
        warnings: list[str] = []
        rank, warning = normalize_severity_rank(draft.severity_rank, parsed_input.severity_labels)
        if warning:
            warnings.append(warning)
        updated = draft.model_copy(update={"severity_rank": rank})
        offending = verify_issue_numbers(updated, facts, parsed_input)
        if offending:
            raise SafetyCheckError(
                "Issue text contains unsupported numbers: " + ", ".join(offending)
            )
        return updated, warnings

    def build_result(
        draft: IssueDraftContent, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        payload = draft.model_dump(mode="json")
        payload["facts"] = facts.model_dump(mode="json")
        return payload, [(SuggestionKind.ISSUE_DRAFT, payload)]

    return _run_structured(
        AIFeature.ISSUE_WRITER,
        parsed_input,
        messages,
        IssueDraftContent,
        post_validate=post_validate,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def check_action(
    data: ActionCheckerInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(ActionCheckerInput, data)
    messages = action_prompts.build_messages(parsed_input)

    def post_validate(draft: ActionCheckDraft) -> tuple[ActionCheckDraft, list[str]]:
        return verify_action_quotes(draft, parsed_input.supporting_evidence)

    def build_result(
        draft: ActionCheckDraft, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        payload = draft.model_dump(mode="json")
        return payload, [(SuggestionKind.ACTION_CHECK, payload)]

    return _run_structured(
        AIFeature.ACTION_CHECKER,
        parsed_input,
        messages,
        ActionCheckDraft,
        post_validate=post_validate,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def draft_report_summary(
    data: ReportSummaryInput | dict[str, Any],
    *,
    client: AIClient | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(ReportSummaryInput, data)
    messages = report_prompts.build_messages(parsed_input)

    def post_validate(draft: ReportSummaryDraft) -> tuple[ReportSummaryDraft, list[str]]:
        errors = verify_report_summary(draft, parsed_input)
        if errors:
            raise SafetyCheckError("; ".join(errors))
        return draft, []

    def build_result(
        draft: ReportSummaryDraft, warnings: list[str]
    ) -> tuple[dict[str, Any], list[tuple[str, dict]]]:
        payload = draft.model_dump(mode="json")
        return payload, [(SuggestionKind.SUMMARY, payload)]

    return _run_structured(
        AIFeature.REPORT_SUMMARY_WRITER,
        parsed_input,
        messages,
        ReportSummaryDraft,
        post_validate=post_validate,
        build_result=build_result,
        client=client,
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )


def find_similar_past_issues(
    data: SimilarPastIssuesInput | dict[str, Any],
    *,
    embedder: Embedder | None = None,
    organization_id: int | None = None,
    requested_by_id: int | None = None,
    project_id: int | None = None,
    persist: bool = True,
) -> AIResult:
    parsed_input = _coerce(SimilarPastIssuesInput, data)
    _require_persist_ids(persist, organization_id, requested_by_id)
    embedder = embedder or get_embedder()
    hash_data = {
        "query": parsed_input.query,
        "candidate_ids": [candidate.issue_id for candidate in parsed_input.candidates],
        "top_k": parsed_input.top_k,
        "embedder": embedder.model_name,
    }
    run = _begin_run(
        AIFeature.SIMILAR_PAST_ISSUES,
        hash_data,
        model=embedder.model_name,
        prompt_version_value=prompt_version(AIFeature.SIMILAR_PAST_ISSUES),
        organization_id=organization_id,
        requested_by_id=requested_by_id,
        project_id=project_id,
        persist=persist,
    )
    started = perf_counter()
    try:
        query_vector = embedder.embed_query(parsed_input.query)
        matches = rank_similar_issues(
            query_vector, parsed_input.candidates, embedder, parsed_input.top_k
        )
        payload = SimilarIssuesResult(matches=matches).model_dump(mode="json")
    except Exception as exc:
        _fail_run(run, exc, started)
        raise
    _succeed_run(run, "", started)
    return AIResult(payload=payload, run=run)


def edit_suggestion(
    suggestion: AISuggestion | int,
    payload: dict[str, Any],
    *,
    edited_by_id: int,
) -> AISuggestion:
    record = (
        AISuggestion.objects.select_related("run").get(pk=suggestion)
        if isinstance(suggestion, int)
        else suggestion
    )
    _validate_suggestion_actor(
        suggestion=record, membership_id=edited_by_id, field_name="edited_by_id"
    )
    if record.state != SuggestionState.PROPOSED:
        raise ValueError("Only proposed suggestions can be edited.")
    record.edited_payload = payload
    record.edited_by_id = edited_by_id
    record.edited_at = timezone.now()
    record.save(update_fields=["edited_payload", "edited_by_id", "edited_at"])
    return record


def decide_suggestion(
    suggestion: AISuggestion | int,
    *,
    state: SuggestionState | str,
    decided_by_id: int,
) -> AISuggestion:
    record = (
        AISuggestion.objects.select_related("run").get(pk=suggestion)
        if isinstance(suggestion, int)
        else suggestion
    )
    _validate_suggestion_actor(
        suggestion=record, membership_id=decided_by_id, field_name="decided_by_id"
    )
    new_state = SuggestionState(state)
    if new_state == SuggestionState.PROPOSED:
        raise ValueError("A suggestion can only be accepted or rejected.")
    record.state = new_state
    record.decided_by_id = decided_by_id
    record.decided_at = timezone.now()
    record.save(update_fields=["state", "decided_by_id", "decided_at"])
    return record
