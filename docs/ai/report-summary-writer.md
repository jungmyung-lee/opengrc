# AI feature 6: Report summary writer

**Pass mark:** all numbers and references correct, readability >=4/5.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Drafts the report summary and a few key points from supplied project facts. A person accepts or edits it before it is saved.
Entry point: `ai.services.draft_report_summary` (feature key `report_summary_writer`). When persisted it writes one `AIRun` and one `AISuggestion` of kind `summary`.

## Input
`ReportSummaryInput` (`ai/schemas.py`):

- `project_name`: optional string
- `facts`: mapping of names to int, float, string or list-of-strings values; these are the only allowed numeric facts
- `allowed_references`: list of allowed references such as control and issue IDs
- `audience`: optional string, default `"audit committee"`

## Output schema
`ReportSummaryDraft`:

- `summary`: required non-empty plain-text summary
- `key_points`: list of short strings
- `references`: list of reference strings used

Invalid JSON/schema or a post-validation error is retried once, then raises `AISchemaError`; failed persisted runs keep the error/raw output and save no suggestion.

## Prompt and rules
Prompt builder: `ai/prompts/report.py`, version `report_summary_writer.v3`.
Shared system prompt rules apply. The user prompt asks for a concise summary tailored to `DATA.audience` (board/executive readers get significant results and possible effects; management gets specific control gaps and remediation priorities). Every number must appear in `DATA.facts` and be written exactly as it appears there (numerals inside allowed references are also permitted); no computed percentages, ratios or totals and no restating numbers as words or words as numbers. Every reference must appear verbatim in `DATA.allowed_references`; no invented findings, opinions, ratings or trends. A theme may be described only when two or more items in `DATA.facts` share it; uncovered topics are omitted. It asks for plain objective short paragraphs covering scope and key outcomes, concise specific key points grounded strictly in facts, and exactly the allowed references cited in the text. DATA and JSON schema are included.

## Safety checks done in code
`ai.safety.verify_report_summary`:

- extracts numbers from `summary` and `key_points` and requires each to appear among the numbers in `facts`, `allowed_references` or `project_name`; otherwise records `"number <token> is not supported by the project facts"`
- requires every entry in `references` to be in `allowed_references` (trimmed, case-insensitive comparison)
- also scans `summary` and `key_points` for reference-shaped tokens matching `[A-Z]{1,6}-\d+` and requires each to be an allowed reference (case-insensitive)
- any error raises `SafetyCheckError`, which is retried inside structured generation and then fails the run

Output is plain text and is never rendered as HTML.

## Test set and answer key
Test set: `ai/eval/test_sets/report_summary_writer.json` (2 cases `rs-01` procure-to-pay and `rs-02` user access review, each with facts and allowed references). Answer key: `ai/eval/answer_keys/report_summary_writer.json` containing only `readability_min: 4` per case; numbers and references are judged deterministically by the same `verify_report_summary` function.
Scoring in `ai/eval/scorer.py`:

- a case is correct when `verify_report_summary` finds no number or reference errors
- readability is scored by a judge call using the same Groq client and model with the `ReadabilityScore` schema: a strict 1-5 rating where 4 is clear, concise plain professional prose and 5 is excellent; the judge allows one schema attempt and any error records 0 for that case
- the readability average is rounded to 2 decimals and the required minimum is the highest `readability_min` across cases
- pass requires every case to return a valid reply, all cases correct, and average readability at or above the required minimum
