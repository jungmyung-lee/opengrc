from ai.prompts.common import json_block, schema_text, system_message, user_message
from ai.schemas import RiskControlDraft, RiskControlInput

PROMPT_VERSION = "v5"


def build_messages(data: RiskControlInput) -> list[dict[str, str]]:
    payload = {
        "project_name": data.project_name,
        "labels": data.labels,
        "rating_scales": data.rating_scales,
        "objectives": [objective.model_dump() for objective in data.objectives],
    }
    content = f"""\
Draft audit risks and the controls expected to mitigate them, for the objectives in DATA.

Rules:
- Cover every objective in DATA. For each, identify the distinct risks that could prevent it
  from being met, usually 2 to 4. Do not pad the list to reach a number.
- Keep different failure modes (for example unauthorized actions, duplicate or inaccurate
  processing, lack of segregation of duties, unrevoked access) as separate risks. Include a
  failure mode only if it applies to that objective.
- Give each risk at least one control. These are proposed controls for the auditor to confirm;
  do not state or imply that they already exist in the organization.
- Make each control concrete and testable: state the role that performs it, what is done, when
  or on what trigger, and how it prevents or detects the risk.
- Do not repeat or paraphrase the same risk or control. If one control mitigates several risks
  and the schema allows linking it to them, link it instead of rewriting it.
- Use the terminology in DATA.labels where relevant.
- For every rating field, return a 0-based index into the matching list in DATA.rating_scales,
  respecting the order of that list. Return null if the list is empty or omitted, or if DATA
  gives no reasonable basis for the rating.

DATA:
{json_block(payload)}

{schema_text(RiskControlDraft)}"""
    return [system_message(), user_message(content)]
