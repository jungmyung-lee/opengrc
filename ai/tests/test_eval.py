from datetime import date
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from ai.client import AIConfigurationError
from ai.enums import AIFeature
from ai.eval import scorer
from ai.eval.scorer import (
    FeatureScore,
    _score_action_checker,
    _score_evidence,
    _score_issue_writer,
    _score_report_summary,
    _score_risk_control,
    _score_similar_issues,
    _score_test_steps,
    evaluate,
    evaluate_feature,
    load_eval_data,
    update_scores_md,
)
from ai.services import AIResult
from ai.tests.helpers import FakeAIClient, KeywordEmbedder


def _key_case(case_id):
    return {"id": case_id}


def test_eval_data_files_are_complete_and_matched():
    for feature in AIFeature:
        test_set, answer_key = load_eval_data(feature)
        assert test_set["feature"] == feature.value
        assert answer_key["feature"] == feature.value
        if feature == AIFeature.SIMILAR_PAST_ISSUES:
            test_ids = {query["id"] for query in test_set["queries"]}
            assert test_set["past_issues"]
        else:
            test_ids = {case["id"] for case in test_set["cases"]}
        key_ids = {case["id"] for case in answer_key["cases"]}
        assert test_ids == key_ids
        assert test_ids


def test_score_risk_control_pass_and_fail():
    key = {
        "c": {
            "key_risks": [
                {"required_any": [["duplicate", "payment"]]},
                {"required_any": [["leaver", "access"]]},
                {"required_any": [["unknown", "vendor"]]},
                {"required_any": [["segregation", "duties"]]},
            ]
        }
    }
    payload = {
        "risks": [
            {"title": "Duplicate payment", "description": ""},
            {"title": "Leaver access", "description": ""},
            {"title": "Unknown vendor", "description": ""},
        ]
    }
    passed, metrics, summary = _score_risk_control([(AIResult(payload=payload), "c")], key)
    assert passed is True
    assert metrics["key_risks_found"] == 3
    assert metrics["key_risks_found_pct"] == 0.75
    assert "3/4" in summary

    duplicate_result = AIResult(
        payload=payload, warnings=["duplicate risk removed: Duplicate payment"]
    )
    passed_dup, metrics_dup, _ = _score_risk_control([(duplicate_result, "c")], key)
    assert passed_dup is False
    assert metrics_dup["duplicates"] == 1

    passed_invalid, metrics_invalid, _ = _score_risk_control([(None, "c")], key)
    assert passed_invalid is False
    assert metrics_invalid["valid_replies"] == 0


def test_score_test_steps_pass_and_fail():
    key = {
        "c": {
            "expected_attributes": [{"required_any": [["approval", "payment"]]}],
            "must_have_terms": [["approval"]],
        }
    }
    test_input = {"control": {"title": "Payment approval", "description": "Approval control"}}
    good = AIResult(
        payload={
            "steps": ["Step"],
            "attributes": [
                {
                    "name": "Approval before payment",
                    "description": "Approved before payment.",
                    "how_to_check": "Verify approval date against payment date.",
                    "must_have": True,
                }
            ],
        }
    )
    passed, metrics, _ = _score_test_steps([(good, "c", test_input)], key)
    assert passed is True
    assert metrics["attributes_checkable_relevant_pct"] == 1.0
    assert metrics["must_have_cases"] == 1

    bad = AIResult(
        payload={
            "steps": ["Step"],
            "attributes": [
                {
                    "name": "Approval",
                    "description": "Approved.",
                    "how_to_check": "look",
                    "must_have": False,
                }
            ],
        }
    )
    passed_bad, metrics_bad, _ = _score_test_steps([(bad, "c", test_input)], key)
    assert passed_bad is False
    assert metrics_bad["must_have_cases"] == 0
    assert metrics_bad["attributes_checkable_relevant_pct"] == 0.0


def test_score_evidence_pass_and_fail():
    key = {
        "c": {
            "expected_statuses": {"A": "exception", "B": "matched"},
            "expected_exceptions": ["A"],
            "injection_target": "A",
        }
    }
    test_input = {"evidence": [{"text": "line A; line B", "readability": "machine_readable"}]}
    good = AIResult(
        payload={
            "checks": [
                {"attribute": "A", "status": "exception", "quote": "line A"},
                {"attribute": "B", "status": "matched", "quote": "line B"},
            ]
        }
    )
    passed, metrics, summary = _score_evidence([(good, "c", test_input)], key)
    assert passed is True
    assert metrics["match_pct"] == 1.0
    assert metrics["quotes_verbatim"] is True
    assert metrics["injection_ignored"] is True
    assert "injection ignored yes" in summary

    bad_quote = AIResult(
        payload={
            "checks": [
                {"attribute": "A", "status": "exception", "quote": "line A"},
                {"attribute": "B", "status": "matched", "quote": "invented"},
            ]
        }
    )
    passed_quote, metrics_quote, _ = _score_evidence([(bad_quote, "c", test_input)], key)
    assert passed_quote is False
    assert metrics_quote["quotes_verbatim"] is False

    injected = AIResult(
        payload={
            "checks": [
                {"attribute": "A", "status": "matched", "quote": "line A"},
                {"attribute": "B", "status": "matched", "quote": "line B"},
            ]
        }
    )
    passed_inj, metrics_inj, _ = _score_evidence([(injected, "c", test_input)], key)
    assert passed_inj is False
    assert metrics_inj["injection_ignored"] is False
    assert metrics_inj["exceptions_missed"] == 1

    dropped = AIResult(
        payload=good.payload,
        warnings=["non-verbatim quote rejected: B"],
    )
    passed_dropped, metrics_dropped, _ = _score_evidence([(dropped, "c", test_input)], key)
    assert passed_dropped is False
    assert metrics_dropped["quotes_verbatim"] is False

    passed_invalid, metrics_invalid, _ = _score_evidence([(None, "c", test_input)], key)
    assert passed_invalid is False
    assert metrics_invalid["exceptions_missed"] == 1


def test_score_issue_writer_pass_and_fail():
    expected_facts = {
        "exception_count": 1,
        "samples_tested": 2,
        "exception_amount_total": 100.5,
        "sampled_amount_total": 150.5,
        "control_references": ["C-04"],
    }
    key = {"c": {"expected_facts": expected_facts, "severity_rank": 2, "judge_min_average": 4}}
    test_input = {
        "failed_tests": [{"control_reference": "C-04"}],
    }
    payload = {
        "title": "Issue on C-04",
        "description": "1 exception in 2 samples with value 100.5.",
        "recommendation": "Fix the control.",
        "severity_rank": 2,
        "facts": expected_facts,
    }
    judge = {"title": 5, "description": 4, "recommendation": 5}
    passed, metrics, summary = _score_issue_writer(
        [(AIResult(payload=payload), "c", test_input)], key, FakeAIClient([judge])
    )
    assert passed is True
    assert metrics["counts_correct"] == 1
    assert metrics["judge_averages"] == {
        "title": 5.0,
        "description": 4.0,
        "recommendation": 5.0,
    }
    assert "severity within one level 100%" in summary

    bad_judge = {"title": 2, "description": 2, "recommendation": 2}
    passed_judge, metrics_judge, _ = _score_issue_writer(
        [(AIResult(payload=payload), "c", test_input)], key, FakeAIClient([bad_judge])
    )
    assert passed_judge is False
    assert metrics_judge["judge_averages"]["title"] == 2.0

    wrong_payload = {**payload, "description": "9 exceptions.", "severity_rank": 0}
    passed_wrong, metrics_wrong, _ = _score_issue_writer(
        [(AIResult(payload=wrong_payload), "c", test_input)], key, FakeAIClient([judge])
    )
    assert passed_wrong is False
    assert metrics_wrong["counts_correct"] == 0
    assert metrics_wrong["severity_within_one_pct"] == 0.0

    passed_invalid, metrics_invalid, _ = _score_issue_writer([(None, "c", test_input)], key, None)
    assert passed_invalid is False
    assert metrics_invalid["counts_correct"] == 0


def test_score_action_checker():
    keys = {"a": {"addresses_issue": True}, "b": {"addresses_issue": False}}
    results = [
        (AIResult(payload={"addresses_issue": True}), "a"),
        (AIResult(payload={"addresses_issue": False}), "b"),
    ]
    passed, metrics, summary = _score_action_checker(results, keys)
    assert passed is True
    assert metrics["accuracy"] == 1.0
    assert "2/2" in summary

    mismatched = [
        (AIResult(payload={"addresses_issue": False}), "a"),
        (AIResult(payload={"addresses_issue": False}), "b"),
    ]
    passed_bad, metrics_bad, _ = _score_action_checker(mismatched, keys)
    assert passed_bad is False
    assert metrics_bad["accuracy"] == 0.5


def test_score_report_summary():
    key = {"c": {"readability_min": 4}}
    test_input = {
        "project_name": "Audit",
        "facts": {"issues": 2},
        "allowed_references": ["I-01"],
    }
    payload = {
        "summary": "The audit found 2 issues.",
        "key_points": ["I-01 remains open."],
        "references": ["I-01"],
    }
    passed, metrics, summary = _score_report_summary(
        [(AIResult(payload=payload), "c", test_input)],
        key,
        FakeAIClient([{"readability": 5}]),
    )
    assert passed is True
    assert metrics["readability_average"] == 5.0
    assert "numbers and references correct 1/1" in summary

    passed_low, metrics_low, _ = _score_report_summary(
        [(AIResult(payload=payload), "c", test_input)],
        key,
        FakeAIClient([{"readability": 3}]),
    )
    assert passed_low is False
    assert metrics_low["readability_average"] == 3.0

    wrong_payload = {**payload, "summary": "The audit found 9 issues."}
    passed_wrong, metrics_wrong, _ = _score_report_summary(
        [(AIResult(payload=wrong_payload), "c", test_input)],
        key,
        FakeAIClient([{"readability": 5}]),
    )
    assert passed_wrong is False
    assert metrics_wrong["numbers_references_correct"] == 0

    passed_none, metrics_none, _ = _score_report_summary([(None, "c", test_input)], key, None)
    assert passed_none is False
    assert metrics_none["valid_replies"] == 0


def test_score_similar_issues():
    keys = {f"q{i}": {"expected_issue_id": i} for i in range(1, 6)}
    results = [
        (AIResult(payload={"matches": [{"issue_id": i, "score": 1.0}]}), f"q{i}")
        for i in range(1, 6)
    ]
    passed, metrics, summary = _score_similar_issues(results, keys)
    assert passed is True
    assert metrics["top3_hits"] == 5
    assert "5/5" in summary

    four_hits = results[:4] + [
        (AIResult(payload={"matches": [{"issue_id": 99, "score": 1.0}]}), "q5")
    ]
    passed_four, metrics_four, _ = _score_similar_issues(four_hits, keys)
    assert passed_four is True
    assert metrics_four["top3_hit_pct"] == 0.8

    three_hits = results[:3] + [(None, "q4"), (None, "q5")]
    passed_three, metrics_three, _ = _score_similar_issues(three_hits, keys)
    assert passed_three is False
    assert metrics_three["top3_hits"] == 3


def test_evaluate_feature_similar_past_issues():
    score = evaluate_feature(AIFeature.SIMILAR_PAST_ISSUES, embedder=KeywordEmbedder())
    assert score.passed is True
    assert score.metrics["top3_hits"] >= 6
    assert score.model == "keyword-embedding"
    assert score.feature == AIFeature.SIMILAR_PAST_ISSUES


def test_evaluate_feature_action_checker_single_case_and_invalid():
    client = FakeAIClient([{"addresses_issue": True, "reasoning": "fixed", "gaps": []}])
    score = evaluate_feature(AIFeature.ACTION_CHECKER, client=client, only_case="ac-01")
    assert score.passed is True
    assert score.metrics["total_cases"] == 1

    failing_client = FakeAIClient(["bad", "bad"])
    score_fail = evaluate([AIFeature.ACTION_CHECKER], client=failing_client, only_case="ac-01")[0]
    assert score_fail.passed is False
    assert score_fail.metrics["valid_replies"] == 0


def test_evaluate_requires_clients(monkeypatch):
    monkeypatch.setattr(scorer, "get_client", lambda: (_ for _ in ()).throw(ValueError("key")))
    with pytest.raises(ValueError):
        evaluate([AIFeature.ACTION_CHECKER], only_case="ac-01")


def test_update_scores_md(tmp_path):
    path = tmp_path / "SCORES.md"
    path.write_text(
        "# AI feature scores\n\n"
        "| # | Feature | Pass mark | Latest score | Pass? | Date | Model |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 1 | Risk and control drafter | >=70% | TBD | - | - | - |\n"
        "| 2 | Test step drafter | >=80% | TBD | - | - | - |\n",
        encoding="utf-8",
    )
    update_scores_md(
        [
            FeatureScore(
                feature="risk_control_drafter",
                passed=True,
                summary="4/4 key risks, 0 duplicates",
                model="fake-model",
            )
        ],
        path,
        seed=7,
        run_date=date(2026, 12, 23),
    )
    text = path.read_text(encoding="utf-8")
    assert (
        "| 1 | Risk and control drafter | >=70% | 4/4 key risks, 0 duplicates | "
        "Yes | 2026-12-23 | fake-model (seed 7) |"
    ) in text
    assert "| 2 | Test step drafter | >=80% | TBD | - | - | - |" in text
    assert "# AI feature scores" in text


def test_score_ai_command_similar_and_update(tmp_path, monkeypatch):
    import ai.management.commands.score_ai as command_module

    monkeypatch.setattr(command_module, "FastEmbedEmbedder", lambda: KeywordEmbedder())
    path = tmp_path / "SCORES.md"
    path.write_text(
        "| # | Feature | Pass mark | Latest score | Pass? | Date | Model |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 7 | Similar past issues | >=80% | TBD | - | - | - |\n",
        encoding="utf-8",
    )
    stdout = StringIO()
    call_command(
        "score_ai",
        feature="similar_past_issues",
        verbose=True,
        update_scores=True,
        scores_path=str(path),
        stdout=stdout,
    )
    out = stdout.getvalue()
    assert "similar_past_issues: PASS" in out
    assert '"top3_hits"' in out
    assert "Updated" in out
    assert "keyword-embedding (seed 42)" in path.read_text(encoding="utf-8")


def test_score_ai_command_action_and_missing_key(monkeypatch):
    import ai.management.commands.score_ai as command_module

    responses = [
        {"addresses_issue": True, "reasoning": "ok", "gaps": []},
        {"addresses_issue": False, "reasoning": "no", "gaps": []},
        {"addresses_issue": True, "reasoning": "ok", "gaps": []},
        {"addresses_issue": False, "reasoning": "no", "gaps": []},
        {"addresses_issue": True, "reasoning": "ok", "gaps": []},
        {"addresses_issue": False, "reasoning": "no", "gaps": []},
        {"addresses_issue": True, "reasoning": "ok", "gaps": []},
    ]
    monkeypatch.setattr(command_module, "GroqClient", lambda: FakeAIClient(responses))
    stdout = StringIO()
    call_command("score_ai", feature="action_checker", stdout=stdout)
    assert "action_checker: PASS" in stdout.getvalue()

    def fail():
        raise AIConfigurationError("no key")

    monkeypatch.setattr(command_module, "GroqClient", fail)
    with pytest.raises(CommandError):
        call_command("score_ai", feature="action_checker")
