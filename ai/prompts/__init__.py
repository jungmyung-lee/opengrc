from ai.enums import AIFeature
from ai.prompts import action, evidence, issue, report, risk_control, test_step

PROMPT_VERSIONS = {
    AIFeature.RISK_CONTROL_DRAFTER: f"risk_control_drafter.{risk_control.PROMPT_VERSION}",
    AIFeature.TEST_STEP_DRAFTER: f"test_step_drafter.{test_step.PROMPT_VERSION}",
    AIFeature.EVIDENCE_CHECKER: f"evidence_checker.{evidence.PROMPT_VERSION}",
    AIFeature.ISSUE_WRITER: f"issue_writer.{issue.PROMPT_VERSION}",
    AIFeature.ACTION_CHECKER: f"action_checker.{action.PROMPT_VERSION}",
    AIFeature.REPORT_SUMMARY_WRITER: f"report_summary_writer.{report.PROMPT_VERSION}",
    AIFeature.SIMILAR_PAST_ISSUES: "similar_past_issues.v1",
}


def prompt_version(feature: AIFeature | str) -> str:
    return PROMPT_VERSIONS[AIFeature(feature)]
