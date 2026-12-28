import pytest

from ai.client import AIInputError, AISchemaError
from ai.enums import SuggestionKind
from ai.services import (
    check_action,
    check_evidence,
    draft_issue,
    draft_report_summary,
    draft_risks_and_controls,
    draft_test_steps,
)
from ai.tests.helpers import FakeAIClient, make_membership, make_organization


def test_draft_risks_and_controls_cleans_and_builds_suggestions():
    client = FakeAIClient(
        [
            {
                "risks": [
                    {
                        "objective_title": "payments valid",
                        "title": "Duplicate payments",
                        "description": "Same invoice paid twice.",
                        "inherent_rating": 1,
                        "residual_rating": 9,
                        "controls": [
                            {"title": "Duplicate check", "description": "Blocks repeats."},
                            {"title": "duplicate check", "description": "Again."},
                        ],
                    },
                    {
                        "objective_title": "payments valid",
                        "title": "Duplicate payments",
                        "description": "Repeat.",
                        "controls": [],
                    },
                ]
            }
        ]
    )
    result = draft_risks_and_controls(
        {
            "objectives": [{"title": "Payments valid"}],
            "labels": {"risk": "Risk", "control": "Control"},
            "rating_scales": {
                "inherent_risk": ["Low", "High"],
                "residual_risk": ["Low", "High"],
            },
        },
        client=client,
        persist=False,
    )
    risks = result.payload["risks"]
    assert len(risks) == 1
    assert risks[0]["objective_title"] == "Payments valid"
    assert risks[0]["residual_rating"] is None
    assert len(risks[0]["controls"]) == 1
    assert any("duplicate risk removed" in warning for warning in result.warnings)
    prompt = client.calls[0]["messages"][1]["content"]
    assert "Risk" in prompt and "inherent_risk" in prompt


@pytest.mark.django_db
def test_draft_risks_and_controls_persists_risk_and_control_suggestions():
    organization = make_organization()
    requester = make_membership(organization)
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
    result = draft_risks_and_controls(
        {"objectives": [{"title": "Payments valid"}]},
        client=client,
        organization_id=organization.pk,
        requested_by_id=requester.pk,
    )
    assert [suggestion.kind for suggestion in result.suggestions] == [
        SuggestionKind.RISK,
        SuggestionKind.CONTROL,
    ]
    control_payload = result.suggestions[1].payload
    assert control_payload["risk_title"] == "Duplicate payments"
    assert control_payload["objective_title"] == "Payments valid"


def test_draft_test_steps_retries_when_must_have_missing():
    invalid = {
        "steps": ["Select payments."],
        "attributes": [
            {
                "name": "Approval",
                "description": "Approved",
                "how_to_check": "Compare approval dates.",
                "must_have": False,
            }
        ],
    }
    valid = {
        "steps": ["Select payments and compare dates."],
        "attributes": [
            {
                "name": "Approval before payment",
                "description": "Approved before payment.",
                "how_to_check": "Compare approval date with paid date.",
                "must_have": True,
            }
        ],
    }
    client = FakeAIClient([invalid, valid])
    result = draft_test_steps(
        {"control": {"reference": "C-04", "title": "Three-way match"}},
        client=client,
        persist=False,
    )
    assert result.payload["attributes"][0]["must_have"] is True
    assert len(client.calls) == 2


def test_check_evidence_filters_manual_items_and_rejects_empty():
    with pytest.raises(AIInputError):
        check_evidence(
            {
                "attributes": ["A"],
                "evidence": [{"name": "scan.pdf", "text": "", "readability": "manual_review_only"}],
            },
            client=FakeAIClient([]),
            persist=False,
        )

    client = FakeAIClient(
        [
            {
                "checks": [
                    {
                        "attribute": "A",
                        "status": "matched",
                        "quote": "GOOD evidence",
                        "reasoning": "seen",
                    }
                ],
                "summary": "One check.",
            }
        ]
    )
    result = check_evidence(
        {
            "attributes": ["A"],
            "evidence": [
                {"name": "text.txt", "text": "GOOD evidence", "readability": "machine_readable"},
                {
                    "name": "scan.pdf",
                    "text": "SECRET_MANUAL",
                    "readability": "manual_review_only",
                },
            ],
        },
        client=client,
        persist=False,
    )
    content = client.calls[0]["messages"][1]["content"]
    assert "GOOD evidence" in content
    assert "SECRET_MANUAL" not in content
    assert "OPENGRC_UNTRUSTED_EVIDENCE_DATA" in content
    assert result.payload["exceptions"] == []
    assert result.payload["checks"][0]["status"] == "matched"


def test_check_evidence_drops_non_verbatim_quote():
    evidence = "PAY-1 paid 2025-03-04 and approved 2025-03-06."
    client = FakeAIClient(
        [
            {
                "checks": [
                    {
                        "attribute": "Approved before payment",
                        "status": "exception",
                        "quote": "paid 2025-03-04 and approved 2025-03-06",
                        "reasoning": "wrong order",
                    },
                    {
                        "attribute": "Leaver access revoked",
                        "status": "matched",
                        "quote": "access removed",
                        "reasoning": "invented",
                    },
                ],
                "summary": "Findings.",
            }
        ]
    )
    result = check_evidence(
        {
            "attributes": ["Approved before payment", "Leaver access revoked"],
            "evidence": [{"name": "evidence.txt", "text": evidence}],
        },
        client=client,
        persist=False,
    )
    assert result.payload["exceptions"] == ["Approved before payment"]
    by_name = {check["attribute"]: check for check in result.payload["checks"]}
    assert by_name["Leaver access revoked"]["status"] == "not_found"
    assert by_name["Leaver access revoked"]["quote"] is None
    assert any("non-verbatim quote rejected" in warning for warning in result.warnings)


def test_draft_issue_retries_on_unsupported_number_and_includes_facts():
    data = {
        "project_name": "Kestrel 2025 Audit",
        "severity_labels": ["Low", "Medium", "High"],
        "failed_tests": [
            {
                "control_reference": "C-04",
                "control_title": "Three-way match",
                "sample_findings": [
                    {"reference": "P1", "result": "exception", "amount": 100.5},
                    {"reference": "P2", "result": "pass", "amount": 50},
                ],
            }
        ],
    }
    invalid = {
        "title": "Issue on C-04",
        "description": "99 exceptions were found.",
        "recommendation": "Fix the control.",
        "severity_rank": 2,
    }
    valid = {
        "title": "Issue on C-04",
        "description": "1 exception in 2 samples with value 100.5.",
        "recommendation": "Enforce approval before payment.",
        "severity_rank": 2,
    }
    client = FakeAIClient([invalid, valid])
    result = draft_issue(data, client=client, persist=False)
    assert len(client.calls) == 2
    assert result.payload["facts"] == {
        "exception_count": 1,
        "samples_tested": 2,
        "exception_amount_total": 100.5,
        "sampled_amount_total": 150.5,
        "control_references": ["C-04"],
    }
    assert result.payload["severity_rank"] == 2
    assert result.warnings == []
    prompt = client.calls[0]["messages"][1]["content"]
    assert '"exception_count": 1' in prompt
    assert '"rank": 2' in prompt


def test_draft_issue_warns_for_rating_outside_scale():
    client = FakeAIClient(
        [
            {
                "title": "Issue",
                "description": "1 exception in 1 sample.",
                "recommendation": "Fix it.",
                "severity_rank": 8,
            }
        ]
    )
    result = draft_issue(
        {
            "severity_labels": ["Low", "High"],
            "failed_tests": [
                {
                    "control_reference": "C-1",
                    "control_title": "Control",
                    "sample_findings": [{"reference": "P1", "result": "exception"}],
                }
            ],
        },
        client=client,
        persist=False,
    )
    assert result.payload["severity_rank"] is None
    assert any("outside the scale" in warning for warning in result.warnings)


def test_check_action_filters_quotes_and_handles_no_evidence():
    client = FakeAIClient(
        [
            {
                "addresses_issue": True,
                "reasoning": "The rule blocks duplicates.",
                "gaps": [],
                "quotes": ["rule active", "made up quote"],
            },
            {
                "addresses_issue": False,
                "reasoning": "No fix.",
                "gaps": ["Approval still unchecked."],
                "quotes": [],
            },
        ]
    )
    first = check_action(
        {
            "issue": {"title": "Duplicate payments", "description": "desc"},
            "action": {"title": "Rule added", "description": "desc"},
            "supporting_evidence": "Configuration: rule active now.",
        },
        client=client,
        persist=False,
    )
    assert first.payload["addresses_issue"] is True
    assert first.payload["quotes"] == ["rule active"]
    assert any("non-verbatim quote rejected" in warning for warning in first.warnings)

    second = check_action(
        {
            "issue": {"title": "Issue"},
            "action": {"title": "Action"},
        },
        client=client,
        persist=False,
    )
    assert second.payload["addresses_issue"] is False
    assert second.payload["gaps"] == ["Approval still unchecked."]


def test_draft_report_summary_retries_on_bad_number():
    data = {
        "project_name": "Kestrel 2025 Audit",
        "facts": {"issues": 2, "exceptions": 4},
        "allowed_references": ["C-04", "I-01"],
    }
    invalid = {"summary": "We found 9 issues.", "key_points": [], "references": ["C-04"]}
    valid = {
        "summary": "The audit found 2 issues and 4 exceptions (C-04).",
        "key_points": ["Issue I-01 remains open."],
        "references": ["C-04", "I-01"],
    }
    client = FakeAIClient([invalid, valid])
    result = draft_report_summary(data, client=client, persist=False)
    assert len(client.calls) == 2
    assert result.payload["references"] == ["C-04", "I-01"]
    assert result.warnings == []


def test_draft_report_summary_fails_after_repeated_bad_reference():
    client = FakeAIClient(
        [
            {
                "summary": "The audit found 2 issues (I-99).",
                "key_points": [],
                "references": ["I-99"],
            },
            {
                "summary": "The audit found 2 issues (I-99).",
                "key_points": [],
                "references": ["I-99"],
            },
        ]
    )
    with pytest.raises(AISchemaError):
        draft_report_summary(
            {
                "facts": {"issues": 2},
                "allowed_references": ["I-01"],
            },
            client=client,
            persist=False,
        )
    assert len(client.calls) == 2
