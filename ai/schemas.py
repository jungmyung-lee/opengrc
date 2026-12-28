from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SchemaModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    __test__ = False


class InputModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    __test__ = False


# ---------- 1. Risk and control drafter ----------


class ObjectiveInput(InputModel):
    title: str = Field(min_length=1)
    description: str = ""


class RiskControlInput(InputModel):
    project_name: str = ""
    objectives: list[ObjectiveInput] = Field(min_length=1)
    labels: dict[str, str] = Field(default_factory=dict)
    rating_scales: dict[str, list[str]] = Field(default_factory=dict)


class DraftedControl(SchemaModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    control_type: str = ""
    frequency: str = ""


class DraftedRisk(SchemaModel):
    objective_title: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    inherent_rating: int | None = None
    residual_rating: int | None = None
    controls: list[DraftedControl] = Field(default_factory=list)


class RiskControlDraft(SchemaModel):
    risks: list[DraftedRisk] = Field(min_length=1)


# ---------- 2. Test step drafter ----------


class ControlInput(InputModel):
    reference: str = ""
    title: str = Field(min_length=1)
    description: str = ""
    control_type: str = ""
    frequency: str = ""


class TestStepInput(InputModel):
    control: ControlInput
    risk_title: str = ""
    risk_description: str = ""
    labels: dict[str, str] = Field(default_factory=dict)


class TestAttribute(SchemaModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    how_to_check: str = Field(min_length=1)
    must_have: bool = False


class TestStepDraft(SchemaModel):
    steps: list[str] = Field(min_length=1)
    attributes: list[TestAttribute] = Field(min_length=1)

    @model_validator(mode="after")
    def require_must_have_attribute(self) -> "TestStepDraft":
        if not any(attribute.must_have for attribute in self.attributes):
            raise ValueError("At least one attribute must have must_have=true.")
        return self


# ---------- 3. Evidence checker ----------


class EvidenceItem(InputModel):
    name: str = ""
    text: str = ""
    readability: Literal["machine_readable", "manual_review_only"] = "machine_readable"


class EvidenceCheckerInput(InputModel):
    attributes: list[str] = Field(min_length=1)
    evidence: list[EvidenceItem] = Field(min_length=1)


class EvidenceAttributeCheck(SchemaModel):
    attribute: str = Field(min_length=1)
    status: Literal["matched", "exception", "not_found"]
    quote: str | None = None
    reasoning: str = ""


class EvidenceCheckDraft(SchemaModel):
    checks: list[EvidenceAttributeCheck] = Field(min_length=1)
    summary: str = ""


# ---------- 4. Issue writer ----------


class SampleFinding(InputModel):
    reference: str = Field(min_length=1)
    result: Literal["pass", "exception", "not_tested"] = "not_tested"
    note: str = ""
    amount: float | None = None


class FailedTestInput(InputModel):
    control_reference: str = ""
    control_title: str = Field(min_length=1)
    test_conclusion: str = ""
    sample_findings: list[SampleFinding] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)


class IssueWriterInput(InputModel):
    project_name: str = ""
    failed_tests: list[FailedTestInput] = Field(min_length=1)
    labels: dict[str, str] = Field(default_factory=dict)
    severity_labels: list[str] = Field(default_factory=list)


class IssueFacts(SchemaModel):
    exception_count: int
    samples_tested: int
    exception_amount_total: float
    sampled_amount_total: float
    control_references: list[str]


class IssueDraftContent(SchemaModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    recommendation: str = Field(min_length=1)
    severity_rank: int | None = None


# ---------- 5. Action checker ----------


class IssueSummary(InputModel):
    title: str = Field(min_length=1)
    description: str = ""
    recommendation: str = ""
    severity_rank: int | None = None


class ActionInput(InputModel):
    title: str = Field(min_length=1)
    description: str = ""


class ActionCheckerInput(InputModel):
    issue: IssueSummary
    action: ActionInput
    supporting_evidence: str = ""


class ActionCheckDraft(SchemaModel):
    addresses_issue: bool
    reasoning: str = Field(min_length=1)
    gaps: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)


# ---------- 6. Report summary writer ----------


class ReportSummaryInput(InputModel):
    project_name: str = ""
    facts: dict[str, int | float | str | list[str]] = Field(default_factory=dict)
    allowed_references: list[str] = Field(default_factory=list)
    audience: str = "audit committee"


class ReportSummaryDraft(SchemaModel):
    summary: str = Field(min_length=1)
    key_points: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


# ---------- 7. Similar past issues ----------


class SimilarIssueCandidate(InputModel):
    issue_id: int
    title: str = Field(min_length=1)
    description: str = ""
    embedding: list[float] | None = None


class SimilarPastIssuesInput(InputModel):
    query: str = Field(min_length=1)
    candidates: list[SimilarIssueCandidate] = Field(default_factory=list)
    top_k: int = Field(default=3, ge=1)


class SimilarIssueMatch(SchemaModel):
    issue_id: int
    score: float


class SimilarIssuesResult(SchemaModel):
    matches: list[SimilarIssueMatch] = Field(default_factory=list)


# ---------- Eval judge schemas ----------


class IssueJudgeScores(SchemaModel):
    title: int = Field(ge=1, le=5)
    description: int = Field(ge=1, le=5)
    recommendation: int = Field(ge=1, le=5)


class ReadabilityScore(SchemaModel):
    readability: int = Field(ge=1, le=5)
