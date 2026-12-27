import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel

from ai.schemas import (
    ActionCheckDraft,
    EvidenceAttributeCheck,
    EvidenceCheckDraft,
    IssueDraftContent,
    IssueFacts,
    IssueWriterInput,
    ReportSummaryDraft,
    ReportSummaryInput,
    RiskControlDraft,
    RiskControlInput,
)

_NUMBER_RE = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?")
_REFERENCE_RE = re.compile(r"\b[A-Z]{1,6}-\d+\b")


def normalize_title(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", value.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def hash_input(data: BaseModel | dict[str, Any]) -> str:
    if isinstance(data, BaseModel):
        raw = data.model_dump(mode="json", exclude_none=True)
    else:
        raw = data
    encoded = json.dumps(raw, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def fence_untrusted(text: str, label: str = "EVIDENCE") -> str:
    marker = f"OPENGRC_UNTRUSTED_{label.upper()}_DATA"
    candidate = marker
    suffix = 1
    while candidate in text:
        suffix += 1
        candidate = f"{marker}_{suffix}"
    return f"<<<{candidate}_START>>>\n{text}\n<<<{candidate}_END>>>"


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _clean_rating(
    value: int | None, scale: list[str], field: str, warnings: list[str]
) -> int | None:
    if not scale:
        if value is not None:
            warnings.append(f"{field} rating ignored because the project type has no scale.")
        return None
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < len(scale):
        warnings.append(f"{field} rating {value!r} is outside the scale; set to null.")
        return None
    return value


def clean_risk_control_draft(
    draft: RiskControlDraft, data: RiskControlInput
) -> tuple[RiskControlDraft, list[str]]:
    warnings: list[str] = []
    objective_lookup = {objective.title: objective.title for objective in data.objectives}
    objective_lower = {objective.title.lower(): objective.title for objective in data.objectives}
    seen_risks: set[str] = set()
    seen_controls: set[str] = set()
    cleaned_risks = []
    inherent_scale = data.rating_scales.get("inherent_risk") or data.rating_scales.get(
        "inherent", []
    )
    residual_scale = data.rating_scales.get("residual_risk") or data.rating_scales.get(
        "residual", []
    )

    for risk in draft.risks:
        risk_key = normalize_title(risk.title)
        if risk_key in seen_risks:
            warnings.append(f"duplicate risk removed: {risk.title}")
            continue
        seen_risks.add(risk_key)

        objective_title = risk.objective_title
        if objective_title not in objective_lookup:
            matched = objective_lower.get(objective_title.lower())
            if matched:
                objective_title = matched
            else:
                warnings.append(f"unknown objective_title on risk: {risk.objective_title}")

        controls = []
        for control in risk.controls:
            control_key = normalize_title(control.title)
            if control_key in seen_controls:
                warnings.append(f"duplicate control removed: {control.title}")
                continue
            seen_controls.add(control_key)
            controls.append(control)

        cleaned_risks.append(
            risk.model_copy(
                update={
                    "objective_title": objective_title,
                    "inherent_rating": _clean_rating(
                        risk.inherent_rating, inherent_scale, "inherent", warnings
                    ),
                    "residual_rating": _clean_rating(
                        risk.residual_rating, residual_scale, "residual", warnings
                    ),
                    "controls": controls,
                }
            )
        )

    if not cleaned_risks:
        raise ValueError("The draft contained no usable risks.")

    return draft.model_copy(update={"risks": cleaned_risks}), warnings


def normalize_evidence_draft(
    draft: EvidenceCheckDraft,
    attributes: list[str],
    evidence_texts: str | list[str],
) -> tuple[EvidenceCheckDraft, list[str]]:
    warnings: list[str] = []
    if isinstance(evidence_texts, str):
        sources = [_normalize_newlines(evidence_texts)]
    else:
        sources = [_normalize_newlines(text) for text in evidence_texts]
    by_attribute: dict[str, EvidenceAttributeCheck] = {}
    wanted = {attribute.strip().lower(): attribute for attribute in attributes}

    for check in draft.checks:
        key = check.attribute.strip().lower()
        if key not in wanted:
            warnings.append(f"unknown attribute ignored: {check.attribute}")
            continue
        if key in by_attribute:
            warnings.append(f"duplicate attribute check ignored: {check.attribute}")
            continue
        by_attribute[key] = check

    checks: list[EvidenceAttributeCheck] = []
    for attribute in attributes:
        check = by_attribute.get(attribute.strip().lower())
        if check is None:
            warnings.append(f"missing attribute check added as not_found: {attribute}")
            checks.append(
                EvidenceAttributeCheck(
                    attribute=attribute,
                    status="not_found",
                    quote=None,
                    reasoning="The model returned no check for this attribute.",
                )
            )
            continue
        status = check.status
        quote = check.quote.strip() if check.quote else None
        if status in ("matched", "exception"):
            if not quote:
                warnings.append(f"missing quote rejected: {attribute}")
                status = "not_found"
            elif not any(_normalize_newlines(quote) in source for source in sources):
                warnings.append(f"non-verbatim quote rejected: {attribute}")
                quote = None
                status = "not_found"
        if status == "not_found":
            quote = None
        checks.append(
            check.model_copy(update={"attribute": attribute, "status": status, "quote": quote})
        )

    return draft.model_copy(update={"checks": checks}), warnings


def compute_issue_facts(data: IssueWriterInput) -> IssueFacts:
    exception_count = 0
    samples_tested = 0
    exception_amount = Decimal("0")
    sampled_amount = Decimal("0")
    references: list[str] = []
    for failed_test in data.failed_tests:
        has_exception = False
        for finding in failed_test.sample_findings:
            if finding.result == "not_tested":
                continue
            samples_tested += 1
            amount = Decimal(str(finding.amount or 0))
            sampled_amount += amount
            if finding.result == "exception":
                exception_count += 1
                exception_amount += amount
                has_exception = True
        if has_exception and failed_test.control_reference:
            if failed_test.control_reference not in references:
                references.append(failed_test.control_reference)
    cent = Decimal("0.01")
    return IssueFacts(
        exception_count=exception_count,
        samples_tested=samples_tested,
        exception_amount_total=float(exception_amount.quantize(cent, rounding=ROUND_HALF_UP)),
        sampled_amount_total=float(sampled_amount.quantize(cent, rounding=ROUND_HALF_UP)),
        control_references=references,
    )


def normalize_severity_rank(
    value: int | None, severity_labels: list[str]
) -> tuple[int | None, str | None]:
    if not severity_labels:
        if value is not None:
            return None, "severity rank ignored because no severity scale was provided."
        return None, None
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value < len(severity_labels)
    ):
        return None, f"severity rank {value!r} is outside the scale; set to null."
    return value, None


def _numbers_in(value: Any) -> set[Decimal]:
    found: set[Decimal] = set()
    if isinstance(value, bool):
        return found
    if isinstance(value, (int, float)):
        found.add(Decimal(str(value)))
        return found
    if isinstance(value, str):
        for token in _NUMBER_RE.findall(value):
            try:
                found.add(Decimal(token.replace(",", "")))
            except InvalidOperation:
                continue
        return found
    if isinstance(value, list):
        for item in value:
            found.update(_numbers_in(item))
        return found
    if isinstance(value, dict):
        for item in value.values():
            found.update(_numbers_in(item))
    return found


def _normalize_token(token: str) -> Decimal | None:
    try:
        return Decimal(token.replace(",", ""))
    except InvalidOperation:
        return None


def verify_numbers_in_texts(texts: list[str], allowed_sources: list[Any]) -> list[str]:
    allowed: set[Decimal] = set()
    for source in allowed_sources:
        allowed.update(_numbers_in(source))
    offending: list[str] = []
    for text in texts:
        for token in _NUMBER_RE.findall(text):
            value = _normalize_token(token)
            if value is None or value not in allowed:
                offending.append(token)
    return offending


def verify_issue_numbers(
    content: IssueDraftContent, facts: IssueFacts, data: IssueWriterInput
) -> list[str]:
    extra = [facts.control_references, [test.control_reference for test in data.failed_tests]]
    return verify_numbers_in_texts(
        [content.title, content.description, content.recommendation],
        [facts.model_dump(), extra, data.project_name],
    )


def verify_action_quotes(
    draft: ActionCheckDraft, evidence_text: str | None
) -> tuple[ActionCheckDraft, list[str]]:
    warnings: list[str] = []
    source = _normalize_newlines(evidence_text or "")
    valid: list[str] = []
    for quote in draft.quotes:
        cleaned = quote.strip()
        if not cleaned:
            continue
        if not source or _normalize_newlines(cleaned) not in source:
            message = "non-verbatim quote rejected on action check"
            if message not in warnings:
                warnings.append(message)
            continue
        if cleaned not in valid:
            valid.append(cleaned)
    return draft.model_copy(update={"quotes": valid}), warnings


def verify_report_summary(draft: ReportSummaryDraft, data: ReportSummaryInput) -> list[str]:
    errors: list[str] = []
    allowed_numbers = set()
    allowed_numbers.update(_numbers_in(data.facts))
    allowed_numbers.update(_numbers_in(data.allowed_references))
    allowed_numbers.update(_numbers_in(data.project_name))

    for token in _NUMBER_RE.findall("\n".join([draft.summary, *draft.key_points])):
        value = _normalize_token(token)
        if value is None or value not in allowed_numbers:
            errors.append(f"number {token} is not supported by the project facts")

    allowed_refs = {reference.strip() for reference in data.allowed_references}
    allowed_lower = {reference.lower(): reference for reference in allowed_refs}
    for reference in draft.references:
        cleaned = reference.strip()
        if cleaned not in allowed_refs and cleaned.lower() not in allowed_lower:
            errors.append(f"reference {reference} is not in the allowed references")

    for token in _REFERENCE_RE.findall("\n".join([draft.summary, *draft.key_points])):
        if token not in allowed_refs and token.lower() not in allowed_lower:
            errors.append(f"reference {token} is not in the allowed references")

    return errors
