from django.db import models


class AIFeature(models.TextChoices):
    RISK_CONTROL_DRAFTER = "risk_control_drafter", "Risk and control drafter"
    TEST_STEP_DRAFTER = "test_step_drafter", "Test step drafter"
    EVIDENCE_CHECKER = "evidence_checker", "Evidence checker"
    ISSUE_WRITER = "issue_writer", "Issue writer"
    ACTION_CHECKER = "action_checker", "Action checker"
    REPORT_SUMMARY_WRITER = "report_summary_writer", "Report summary writer"
    SIMILAR_PAST_ISSUES = "similar_past_issues", "Similar past issues"


class AIRunStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class SuggestionState(models.TextChoices):
    PROPOSED = "proposed", "Proposed"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class SuggestionKind(models.TextChoices):
    RISK = "risk", "Risk"
    CONTROL = "control", "Control"
    TEST_STEP = "test_step", "Test step"
    EVIDENCE_CHECK = "evidence_check", "Evidence check"
    ISSUE_DRAFT = "issue_draft", "Issue draft"
    ACTION_CHECK = "action_check", "Action check"
    SUMMARY = "summary", "Summary"
