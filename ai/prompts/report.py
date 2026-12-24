from ai.prompts.common import json_block, schema_text, system_message, user_message
from ai.schemas import ReportSummaryDraft, ReportSummaryInput

PROMPT_VERSION = "v3"


def build_messages(data: ReportSummaryInput) -> list[dict[str, str]]:
    payload = {
        "project_name": data.project_name,
        "audience": data.audience,
        "facts": data.facts,
        "allowed_references": data.allowed_references,
    }
    content = f"""\
Write a concise audit report summary tailored to DATA.audience.

Rules:
- Use only the counts, amounts, facts, and references in DATA. Every number must appear in
  DATA.facts and be written exactly as it appears there; numerals inside an allowed reference
  are also permitted. Do not compute percentages, ratios, or totals, and do not restate
  numbers as words or words as numbers.
- Use only references that appear verbatim in DATA.allowed_references. Do not invent findings,
  overall audit opinions, ratings, or trends.
- Adapt emphasis and depth to DATA.audience: for board or executive readers, the most
  significant results and their possible effects; for management, the specific control gaps
  and remediation priorities.
- Describe something as a theme only if two or more items in DATA.facts share it. If there is
  none, do not claim one.
- Write plain, objective prose in short paragraphs covering scope and key outcomes. Omit any
  topic DATA.facts does not cover.
- Include concise, specific key points grounded strictly in DATA.facts.
- List exactly the references from DATA.allowed_references that are cited anywhere in your
  text, and no others.

DATA:
{json_block(payload)}

{schema_text(ReportSummaryDraft)}"""
    return [system_message(), user_message(content)]
