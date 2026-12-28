from ai.prompts.common import json_block, schema_text, system_message, user_message
from ai.safety import fence_untrusted
from ai.schemas import IssueDraftContent, IssueFacts, IssueWriterInput

PROMPT_VERSION = "v4"


def _severity_scale(labels: list[str]) -> list[dict[str, object]]:
    return [{"rank": rank, "label": label} for rank, label in enumerate(labels)]


def build_messages(data: IssueWriterInput, facts: IssueFacts) -> list[dict[str, str]]:
    failed_tests = []
    for test in data.failed_tests:
        item = test.model_dump()
        if test.evidence_quotes:
            quoted = "\n".join(fence_untrusted(quote, "QUOTE") for quote in test.evidence_quotes)
            item["evidence_quotes"] = quoted
        failed_tests.append(item)
    payload = {
        "project_name": data.project_name,
        "labels": data.labels,
        "severity_scale": _severity_scale(data.severity_labels),
        "failed_tests": failed_tests,
    }
    content = f"""\
Draft an audit issue from the failed tests below.

Rules:
- FACTS is authoritative and computed by code. Use only the counts, amounts, and control
  references in FACTS.
- Do not mention individual sample amounts, sample identifiers, transaction references, or
  sample dates from DATA or from fenced QUOTE blocks.
- Write a clear, specific title.
- Write a factual description covering, in order: the expected control (criteria), if DATA
  states it; what testing found (condition), grounded in FACTS; the risk or impact of the
  failure; and the root cause, only if DATA explicitly states it. If no cause is stated, leave
  it out.
- Describe results as applying to the items tested. Do not extrapolate to the whole population
  or claim that a loss occurred unless FACTS says so.
- Write a practical, verifiable recommendation that addresses the control gap, without
  inventing owner names or target dates.
- Choose severity_rank from the ranks in DATA.severity_scale, using its definitions and
  ordering, based on the impact and scope in FACTS. Use null if the scale is empty.
- Use the terminology in DATA.labels where relevant.

FACTS:
{json_block(facts.model_dump())}

DATA:
{json_block(payload)}

{schema_text(IssueDraftContent)}"""
    return [system_message(), user_message(content)]
