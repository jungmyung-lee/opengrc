from ai.prompts.common import json_block, schema_text, system_message, user_message
from ai.schemas import TestStepDraft, TestStepInput

PROMPT_VERSION = "v4"


def build_messages(data: TestStepInput) -> list[dict[str, str]]:
    payload = {
        "labels": data.labels,
        "control": data.control.model_dump(),
        "risk_title": data.risk_title,
        "risk_description": data.risk_description,
    }
    content = f"""\
Draft the audit test steps and checkable attributes for the control in DATA.

Rules:
- Order the test steps as an auditor performs them.
- Where the control operates on a population of items, include steps to obtain the population,
  confirm it is complete, and select a sample, then inspect or reperform. Put sampling
  guidance only in those steps. Where sampling does not apply (such as a single configuration
  setting), do not add sampling steps.
- Write each attribute as one objective condition that should be TRUE when the control works,
  phrased affirmatively (for example "The request was approved before processing", not
  "Check for unapproved requests").
- Each attribute must be verifiable against documentary or system evidence for a single
  tested item, with a concrete how_to_check procedure.
- Mark one or two attributes as must_have=true: the conditions without which the control
  cannot be considered effective. Leave supporting and administrative checks as false.
  Timing or frequency is must_have only when the control depends on it.
- Do not duplicate steps or attributes.
- Use the terminology in DATA.labels where relevant.

DATA:
{json_block(payload)}

{schema_text(TestStepDraft)}"""
    return [system_message(), user_message(content)]
