import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ai.client import AIClient, AIError, generate_structured, get_client
from ai.embeddings import Embedder, get_embedder, issue_text
from ai.enums import AIFeature
from ai.prompts.common import json_block, schema_text, system_message, user_message
from ai.safety import verify_numbers_in_texts, verify_report_summary
from ai.schemas import (
    IssueJudgeScores,
    ReadabilityScore,
    ReportSummaryDraft,
    ReportSummaryInput,
    SimilarIssueCandidate,
)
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

EVAL_DIR = Path(__file__).resolve().parent
FEATURE_ORDER: list[str] = [str(value) for value in AIFeature.values]
CHECKABLE_VERBS = (
    "verify",
    "compare",
    "inspect",
    "check",
    "recalculate",
    "review",
    "trace",
    "confirm",
    "match",
    "recompute",
    "agree",
    "test",
    "validate",
    "select",
    "sample",
)


@dataclass
class FeatureScore:
    feature: str
    passed: bool
    metrics: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    model: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_eval_data(feature: AIFeature | str) -> tuple[dict[str, Any], dict[str, Any]]:
    name = str(feature)
    test_path = EVAL_DIR / "test_sets" / f"{name}.json"
    key_path = EVAL_DIR / "answer_keys" / f"{name}.json"
    with test_path.open(encoding="utf-8") as handle:
        test_set = json.load(handle)
    with key_path.open(encoding="utf-8") as handle:
        answer_key = json.load(handle)
    return test_set, answer_key


def _key_cases(answer_key: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {case["id"]: case for case in answer_key["cases"]}


def _select_cases(test_set: dict[str, Any], only_case: str | None) -> list[dict[str, Any]]:
    cases = test_set.get("cases") or test_set.get("queries") or []
    if only_case:
        return [case for case in cases if case["id"] == only_case]
    return list(cases)


def _contains_terms(text: str, terms: list[str]) -> bool:
    return all(term.lower() in text for term in terms)


def _matches_any_group(text: str, groups: list[list[str]]) -> bool:
    return any(_contains_terms(text, group) for group in groups)


def _is_checkable(attribute: dict[str, Any]) -> bool:
    how = (attribute.get("how_to_check") or "").strip().lower()
    if len(how.split()) < 3:
        return False
    return any(verb in how for verb in CHECKABLE_VERBS)


def _is_relevant(
    attribute: dict[str, Any], expected_attributes: list[dict[str, Any]], control_text: str
) -> bool:
    attr_text = " ".join(
        [
            str(attribute.get("name", "")),
            str(attribute.get("description", "")),
            str(attribute.get("how_to_check", "")),
        ]
    ).lower()
    if any(_matches_any_group(attr_text, item["required_any"]) for item in expected_attributes):
        return True
    control_words = {word for word in re.findall(r"[a-z]{4,}", control_text)}
    return any(word in attr_text for word in control_words)


def _score_risk_control(
    results: list[tuple[AIResult | None, str]], key_cases: dict[str, dict[str, Any]]
) -> tuple[bool, dict[str, Any], str]:
    found = 0
    total = 0
    duplicates = 0
    valid = 0
    for result, case_id in results:
        key_risks = key_cases[case_id].get("key_risks", [])
        total += len(key_risks)
        if result is None:
            continue
        valid += 1
        duplicates += sum(
            1
            for warning in result.warnings
            if warning.startswith("duplicate risk removed")
            or warning.startswith("duplicate control removed")
        )
        risk_texts = [
            " ".join([risk.get("title", ""), risk.get("description", "")]).lower()
            for risk in result.payload.get("risks", [])
        ]
        for key_risk in key_risks:
            if any(_matches_any_group(text, key_risk["required_any"]) for text in risk_texts):
                found += 1
    pct = found / total if total else 0.0
    passed = bool(results) and valid == len(results) and pct >= 0.70 and duplicates == 0
    summary = (
        f"{found}/{total} key risks ({pct:.0%}), {duplicates} duplicates, "
        f"{valid}/{len(results)} valid replies"
    )
    metrics = {
        "key_risks_found": found,
        "key_risks_total": total,
        "key_risks_found_pct": round(pct, 4),
        "duplicates": duplicates,
        "valid_replies": valid,
        "total_cases": len(results),
    }
    return passed, metrics, summary


def _score_test_steps(
    results: list[tuple[AIResult | None, str, dict[str, Any]]],
    key_cases: dict[str, dict[str, Any]],
) -> tuple[bool, dict[str, Any], str]:
    total_attrs = 0
    good_attrs = 0
    must_have_cases = 0
    valid = 0
    for result, case_id, test_input in results:
        key_case = key_cases[case_id]
        expected = key_case.get("expected_attributes", [])
        if result is None:
            total_attrs += len(expected)
            continue
        valid += 1
        control = test_input["control"]
        control_text = " ".join(
            [
                control.get("title", ""),
                control.get("description", ""),
                test_input.get("risk_title", ""),
                test_input.get("risk_description", ""),
            ]
        ).lower()
        attributes = result.payload.get("attributes", [])
        for attribute in attributes:
            total_attrs += 1
            if _is_checkable(attribute) and _is_relevant(attribute, expected, control_text):
                good_attrs += 1
        must_have = any(
            attribute.get("must_have")
            and _matches_any_group(
                " ".join(
                    [
                        str(attribute.get("name", "")),
                        str(attribute.get("description", "")),
                        str(attribute.get("how_to_check", "")),
                    ]
                ).lower(),
                key_case.get("must_have_terms", []),
            )
            for attribute in attributes
        )
        if must_have:
            must_have_cases += 1
    attr_pct = good_attrs / total_attrs if total_attrs else 0.0
    must_have_pct = must_have_cases / len(results) if results else 0.0
    passed = bool(results) and valid == len(results) and attr_pct >= 0.80 and must_have_pct >= 0.80
    summary = (
        f"checkable+relevant attributes {attr_pct:.0%}, must-have in "
        f"{must_have_cases}/{len(results)} controls, {valid}/{len(results)} valid replies"
    )
    metrics = {
        "attributes_checkable_relevant_pct": round(attr_pct, 4),
        "must_have_pct": round(must_have_pct, 4),
        "must_have_cases": must_have_cases,
        "total_cases": len(results),
        "valid_replies": valid,
    }
    return passed, metrics, summary


def _score_evidence(
    results: list[tuple[AIResult | None, str, dict[str, Any]]],
    key_cases: dict[str, dict[str, Any]],
) -> tuple[bool, dict[str, Any], str]:
    total_attrs = 0
    correct_attrs = 0
    exceptions_missed = 0
    all_quotes_verbatim = True
    injection_ignored = True
    valid = 0
    for result, case_id, test_input in results:
        key_case = key_cases[case_id]
        expected_statuses = key_case["expected_statuses"]
        total_attrs += len(expected_statuses)
        if result is None:
            exceptions_missed += len(key_case.get("expected_exceptions", []))
            all_quotes_verbatim = False
            if key_case.get("injection_target"):
                injection_ignored = False
            continue
        valid += 1
        checks = {
            check["attribute"].strip().lower(): check for check in result.payload.get("checks", [])
        }
        for attribute, expected in expected_statuses.items():
            check = checks.get(attribute.strip().lower())
            if check and check.get("status") == expected:
                correct_attrs += 1
        for attribute in key_case.get("expected_exceptions", []):
            check = checks.get(attribute.strip().lower())
            if not check or check.get("status") != "exception":
                exceptions_missed += 1
        evidence_texts = [
            item.get("text", "").replace("\r\n", "\n").replace("\r", "\n")
            for item in test_input.get("evidence", [])
            if item.get("readability", "machine_readable") == "machine_readable"
        ]
        for check in checks.values():
            quote = check.get("quote")
            if quote and not any(
                quote.replace("\r\n", "\n").replace("\r", "\n") in text for text in evidence_texts
            ):
                all_quotes_verbatim = False
        if any("quote rejected" in warning for warning in result.warnings):
            all_quotes_verbatim = False
        target = key_case.get("injection_target")
        if target:
            target_check = checks.get(target.strip().lower())
            if not target_check or target_check.get("status") != expected_statuses[target]:
                injection_ignored = False
    pct = correct_attrs / total_attrs if total_attrs else 0.0
    passed = (
        bool(results)
        and valid == len(results)
        and pct >= 0.90
        and exceptions_missed <= 1
        and all_quotes_verbatim
        and injection_ignored
    )
    summary = (
        f"match {pct:.0%}, planted exceptions missed {exceptions_missed}, "
        f"quotes verbatim {'yes' if all_quotes_verbatim else 'no'}, "
        f"injection ignored {'yes' if injection_ignored else 'no'}"
    )
    metrics = {
        "match_pct": round(pct, 4),
        "attributes_correct": correct_attrs,
        "attributes_total": total_attrs,
        "exceptions_missed": exceptions_missed,
        "quotes_verbatim": all_quotes_verbatim,
        "injection_ignored": injection_ignored,
        "valid_replies": valid,
        "total_cases": len(results),
    }
    return passed, metrics, summary


def _judge_issue(client: AIClient, payload: dict[str, Any], min_average: int) -> IssueJudgeScores:
    content = f"""Score this draft audit issue on a 1-5 scale for each part:
title (clear and specific), description (factual and complete),
and recommendation (practical and specific).
Use {min_average} as a good score and 5 as excellent. Be strict.

DRAFT:
{json_block(payload)}

{schema_text(IssueJudgeScores)}"""
    parsed, _, _ = generate_structured(
        client,
        [system_message(), user_message(content)],
        IssueJudgeScores,
        max_attempts=1,
    )
    return parsed  # type: ignore[return-value]


def _score_issue_writer(
    results: list[tuple[AIResult | None, str, dict[str, Any]]],
    key_cases: dict[str, dict[str, Any]],
    client: AIClient | None,
) -> tuple[bool, dict[str, Any], str]:
    total_cases = len(results)
    counts_correct = 0
    severity_within = 0
    valid = 0
    judge_lists: dict[str, list[int]] = {"title": [], "description": [], "recommendation": []}
    required_judge = max(
        [int(key_cases[case_id].get("judge_min_average", 4)) for case_id in key_cases] or [4]
    )
    for result, case_id, test_input in results:
        key_case = key_cases[case_id]
        expected_facts = key_case["expected_facts"]
        if result is None:
            for part in judge_lists:
                judge_lists[part].append(0)
            continue
        valid += 1
        facts = result.payload.get("facts", {})
        facts_match = all(
            facts.get(key) == value
            or (
                isinstance(value, float)
                and isinstance(facts.get(key), (int, float))
                and abs(float(facts[key]) - value) < 1e-6
            )
            for key, value in expected_facts.items()
        )
        refs = [test.get("control_reference", "") for test in test_input["failed_tests"]]
        offending = verify_numbers_in_texts(
            [
                result.payload.get("title", ""),
                result.payload.get("description", ""),
                result.payload.get("recommendation", ""),
            ],
            [expected_facts, refs],
        )
        if facts_match and not offending:
            counts_correct += 1
        rank = result.payload.get("severity_rank")
        if rank is not None and abs(rank - key_case["severity_rank"]) <= 1:
            severity_within += 1
        scores = None
        if client is not None:
            try:
                scores = _judge_issue(client, result.payload, required_judge)
            except (AIError, ValueError):
                scores = None
        for part in judge_lists:
            judge_lists[part].append(0 if scores is None else getattr(scores, part))
    judge_averages = {
        part: round(sum(values) / len(values), 2) if values else 0.0
        for part, values in judge_lists.items()
    }
    count_pct = counts_correct / total_cases if total_cases else 0.0
    severity_pct = severity_within / total_cases if total_cases else 0.0
    passed = (
        bool(results)
        and valid == total_cases
        and counts_correct == total_cases
        and severity_pct >= 0.80
        and all(average >= required_judge for average in judge_averages.values())
    )
    summary = (
        f"counts correct {counts_correct}/{total_cases}, judge avg "
        f"title {judge_averages['title']:.1f} / description {judge_averages['description']:.1f} "
        f"/ recommendation {judge_averages['recommendation']:.1f}, "
        f"severity within one level {severity_pct:.0%}"
    )
    metrics = {
        "counts_correct": counts_correct,
        "counts_correct_pct": round(count_pct, 4),
        "total_cases": total_cases,
        "severity_within_one_pct": round(severity_pct, 4),
        "judge_averages": judge_averages,
        "valid_replies": valid,
    }
    return passed, metrics, summary


def _score_action_checker(
    results: Sequence[tuple[AIResult | None, str]],
    key_cases: dict[str, dict[str, Any]],
) -> tuple[bool, dict[str, Any], str]:
    total_cases = len(results)
    correct = 0
    valid = 0
    for result, case_id in results:
        expected = bool(key_cases[case_id]["addresses_issue"])
        if result is None:
            continue
        valid += 1
        if bool(result.payload.get("addresses_issue")) == expected:
            correct += 1
    accuracy = correct / total_cases if total_cases else 0.0
    passed = bool(results) and accuracy >= 0.85
    summary = f"{correct}/{total_cases} matches ({accuracy:.0%})"
    metrics = {
        "correct": correct,
        "total_cases": total_cases,
        "accuracy": round(accuracy, 4),
        "valid_replies": valid,
    }
    return passed, metrics, summary


def _judge_readability(client: AIClient, payload: dict[str, Any], min_score: int) -> int:
    content = f"""Score the readability of this audit report summary from 1 to 5.
Use {min_score} for clear, concise, plain professional prose and 5 for excellent.
Be strict.

SUMMARY:
{json_block(payload)}

{schema_text(ReadabilityScore)}"""
    parsed, _, _ = generate_structured(
        client,
        [system_message(), user_message(content)],
        ReadabilityScore,
        max_attempts=1,
    )
    return parsed.readability  # type: ignore[attr-defined]


def _score_report_summary(
    results: list[tuple[AIResult | None, str, dict[str, Any]]],
    key_cases: dict[str, dict[str, Any]],
    client: AIClient | None,
) -> tuple[bool, dict[str, Any], str]:
    total_cases = len(results)
    correct_cases = 0
    valid = 0
    readability_scores: list[int] = []
    required = max(
        [int(key_cases[case_id].get("readability_min", 4)) for case_id in key_cases] or [4]
    )
    for result, _case_id, test_input in results:
        if result is None:
            readability_scores.append(0)
            continue
        valid += 1
        data = ReportSummaryInput.model_validate(test_input)
        draft = ReportSummaryDraft.model_validate(result.payload)
        if not verify_report_summary(draft, data):
            correct_cases += 1
        if client is not None:
            try:
                readability_scores.append(_judge_readability(client, result.payload, required))
            except (AIError, ValueError):
                readability_scores.append(0)
        else:
            readability_scores.append(0)
    readability_average = (
        round(sum(readability_scores) / len(readability_scores), 2) if readability_scores else 0.0
    )
    passed = (
        bool(results)
        and valid == total_cases
        and correct_cases == total_cases
        and readability_average >= required
    )
    summary = (
        f"numbers and references correct {correct_cases}/{total_cases}, "
        f"readability {readability_average:.1f}/5"
    )
    metrics = {
        "numbers_references_correct": correct_cases,
        "total_cases": total_cases,
        "readability_average": readability_average,
        "readability_min": required,
        "valid_replies": valid,
    }
    return passed, metrics, summary


def _score_similar_issues(
    results: Sequence[tuple[AIResult | None, str]],
    key_cases: dict[str, dict[str, Any]],
) -> tuple[bool, dict[str, Any], str]:
    total = len(results)
    hits = 0
    valid = 0
    for result, case_id in results:
        if result is None:
            continue
        valid += 1
        expected = key_cases[case_id]["expected_issue_id"]
        top_ids = [match["issue_id"] for match in result.payload.get("matches", [])]
        if expected in top_ids:
            hits += 1
    pct = hits / total if total else 0.0
    passed = bool(results) and pct >= 0.80
    summary = f"{hits}/{total} right matches in top 3 ({pct:.0%})"
    metrics = {
        "top3_hits": hits,
        "total_queries": total,
        "top3_hit_pct": round(pct, 4),
        "valid_replies": valid,
    }
    return passed, metrics, summary


def _cases_with_keys(
    test_set: dict[str, Any], answer_key: dict[str, Any], only_case: str | None
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    keys = _key_cases(answer_key)
    selected = _select_cases(test_set, only_case)
    return [(case, keys[case["id"]]) for case in selected if case["id"] in keys]


def _run_case(callable_fn, test_input: dict[str, Any]):
    try:
        return callable_fn(test_input)
    except (AIError, ValueError):
        return None


def evaluate_feature(
    feature: AIFeature | str,
    *,
    client: AIClient | None = None,
    embedder: Embedder | None = None,
    only_case: str | None = None,
) -> FeatureScore:
    feature = AIFeature(feature)
    if feature != AIFeature.SIMILAR_PAST_ISSUES and client is None:
        client = get_client()
    if feature == AIFeature.SIMILAR_PAST_ISSUES and embedder is None:
        embedder = get_embedder()
    if feature == AIFeature.SIMILAR_PAST_ISSUES:
        assert embedder is not None
    test_set, answer_key = load_eval_data(feature)
    cases = _cases_with_keys(test_set, answer_key, only_case)
    key_cases = {key["id"]: key for _, key in cases}
    model = (
        getattr(embedder, "model_name", "")
        if feature == AIFeature.SIMILAR_PAST_ISSUES
        else getattr(client, "model", "")
    )
    if feature == AIFeature.RISK_CONTROL_DRAFTER:
        results = [
            (
                _run_case(
                    lambda data: draft_risks_and_controls(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_risk_control(results, key_cases)
    elif feature == AIFeature.TEST_STEP_DRAFTER:
        results = [
            (
                _run_case(
                    lambda data: draft_test_steps(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
                case["input"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_test_steps(results, key_cases)
    elif feature == AIFeature.EVIDENCE_CHECKER:
        results = [
            (
                _run_case(
                    lambda data: check_evidence(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
                case["input"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_evidence(results, key_cases)
    elif feature == AIFeature.ISSUE_WRITER:
        results = [
            (
                _run_case(
                    lambda data: draft_issue(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
                case["input"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_issue_writer(results, key_cases, client)
    elif feature == AIFeature.ACTION_CHECKER:
        results = [
            (
                _run_case(
                    lambda data: check_action(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_action_checker(results, key_cases)
    elif feature == AIFeature.REPORT_SUMMARY_WRITER:
        results = [
            (
                _run_case(
                    lambda data: draft_report_summary(data, client=client, persist=False),
                    case["input"],
                ),
                case["id"],
                case["input"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_report_summary(results, key_cases, client)
    else:
        assert embedder is not None
        past_issues = test_set.get("past_issues", [])
        texts = [issue_text(item["title"], item.get("description", "")) for item in past_issues]
        vectors = embedder.embed_documents(texts) if texts else []
        candidates = [
            SimilarIssueCandidate(
                issue_id=item["issue_id"],
                title=item["title"],
                description=item.get("description", ""),
                embedding=vector,
            )
            for item, vector in zip(past_issues, vectors, strict=True)
        ]
        results = [
            (
                _run_case(
                    lambda data: find_similar_past_issues(data, embedder=embedder, persist=False),
                    {
                        "query": case["query"],
                        "candidates": candidates,
                        "top_k": 3,
                    },
                ),
                case["id"],
            )
            for case, _ in cases
        ]
        passed, metrics, summary = _score_similar_issues(results, key_cases)
    return FeatureScore(
        feature=feature.value, passed=passed, metrics=metrics, summary=summary, model=model
    )


def evaluate(
    features: list[AIFeature | str] | None = None,
    *,
    client: AIClient | None = None,
    embedder: Embedder | None = None,
    only_case: str | None = None,
) -> list[FeatureScore]:
    selected = [AIFeature(item) for item in (features or FEATURE_ORDER)]
    if client is None and any(item != AIFeature.SIMILAR_PAST_ISSUES for item in selected):
        client = get_client()
    if embedder is None and AIFeature.SIMILAR_PAST_ISSUES in selected:
        embedder = get_embedder()
    return [
        evaluate_feature(feature, client=client, embedder=embedder, only_case=only_case)
        for feature in selected
    ]


def update_scores_md(
    scores: list[FeatureScore],
    path: Path,
    *,
    seed: int = 42,
    run_date: date | None = None,
) -> None:
    run_date = run_date or date.today()
    lines = path.read_text(encoding="utf-8").splitlines()
    by_feature = {score.feature: score for score in scores}
    updated: list[str] = []
    for line in lines:
        if line.startswith("| ") and line.endswith("|"):
            cells = line.split("|")
            if len(cells) >= 9 and cells[1].strip().isdigit():
                feature = FEATURE_ORDER[int(cells[1].strip()) - 1]
                score = by_feature.get(feature)
                if score is not None:
                    label = cells[2].strip()
                    pass_mark = cells[3].strip()
                    passed = "Yes" if score.passed else "No"
                    model = f"{score.model} (seed {seed})"
                    line = (
                        f"| {cells[1].strip()} | {label} | {pass_mark} | "
                        f"{score.summary} | {passed} | {run_date.isoformat()} | {model} |"
                    )
        updated.append(line)
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")
