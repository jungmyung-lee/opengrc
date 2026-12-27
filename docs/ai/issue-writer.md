# AI feature 4: Issue writer

**Pass mark:** all counts correct, judge average >=4/5 on each part, severity within one level for >=80%.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Drafts an issue write-up from failed tests, using counts and amounts calculated in code rather than by the model. A person accepts or edits every draft before it is saved.
Entry point: `ai.services.draft_issue` (feature key `issue_writer`). When persisted it writes one `AIRun` and one `AISuggestion` of kind `issue_draft`.

## Input
`IssueWriterInput` (`ai/schemas.py`):

- `project_name` (optional)
- `failed_tests`: at least one item with optional `control_reference`, required `control_title`, optional `test_conclusion`, `sample_findings` and `evidence_quotes`
- each sample finding has `reference`, `result` (`pass` | `exception` | `not_tested`), optional `note`, optional `amount`
- `labels`: project-type labels
- `severity_labels`: ordered severity scale from low to high; `severity_rank` is a 0-based index into it, or null when no scale is supplied

Before prompting, `ai.safety.compute_issue_facts` computes `IssueFacts`:

- `exception_count`: findings with result `exception`
- `samples_tested`: findings with result `pass` or `exception`; `not_tested` is skipped
- `exception_amount_total`: sum of exception amounts, rounded half-up to 2 decimals with `Decimal`
- `sampled_amount_total`: sum of tested amounts, rounded half-up to 2 decimals
- `control_references`: unique `control_reference` values from failed tests that have at least one exception, in input order

## Output schema
`IssueDraftContent`:

- `title`, `description`, `recommendation`: required non-empty strings
- `severity_rank`: integer or null

The service payload adds the code-computed `facts` object and stores that combined payload as the suggestion. Invalid JSON/schema or any post-validation error is retried once, then raises `AISchemaError`; persisted failures save the error/raw output and no suggestion.

## Prompt and rules
Prompt builder: `ai/prompts/issue.py`, version `issue_writer.v4`.
The shared system prompt rules apply. The FACTS block is authoritative and code-computed; the model may use only counts, amounts and control references in FACTS. It must not mention individual sample amounts, sample identifiers, transaction references or sample dates from DATA or fenced QUOTE blocks. It writes a clear specific title and a factual description covering, in order: the expected control (criteria) only if DATA states it, what testing found grounded in FACTS, risk/impact, and root cause only if explicitly stated. Results apply to the items tested and must not be extrapolated to the whole population or claim a loss unless FACTS says so. The recommendation must be practical and verifiable without invented owners or target dates. `severity_rank` is chosen from the supplied ordered scale from impact/scope in FACTS, or null if empty. Evidence quotes are fenced individually as untrusted `QUOTE` blocks inside DATA; project labels are supplied in DATA.

## Safety checks done in code
- `compute_issue_facts` owns all counts and amounts; the model's prose cannot change the `facts` payload attached to the suggestion.
- `normalize_severity_rank`: no severity scale means null (with a warning if a rank was supplied); bool, non-int or out-of-range ranks become null with a warning.
- `verify_issue_numbers`: extracts numbers from title, description and recommendation and requires each to appear in code-computed facts, control references, failed-test control references or the project name. Any offending number raises `SafetyCheckError`, which is retried within structured generation and then fails the run.
- Output is plain text; the raw output, error, latency, model and prompt version are logged on `AIRun`.

## Test set and answer key
Test set: `ai/eval/test_sets/issue_writer.json` (5 cases `is-01`..`is-05` with sample findings, amounts, one no-amount access review case and one multi-control case). Answer key: `ai/eval/answer_keys/issue_writer.json` with `expected_facts`, `severity_rank` and `judge_min_average` (4).
Scoring in `ai/eval/scorer.py`:

- counts/amounts are correct when the payload `facts` match every `expected_facts` key (floats compared with 1e-6 tolerance) and the title/description/recommendation contain no numbers outside the expected facts and test control references
- severity is within one level when non-null and `abs(returned - expected) <= 1`
- a judge call uses the same Groq client and model with the `IssueJudgeScores` schema: a strict 1-5 score for title, description and recommendation, where 4 is a good score and 5 excellent; the judge call allows one schema attempt, and any judge error gives 0 for that case
- averages per part are rounded to 2 decimals; the required minimum is the highest `judge_min_average` across cases
- pass requires every case to return a valid reply, all counts correct, severity within one level for >=80% of cases, and every judge average >= the required minimum
