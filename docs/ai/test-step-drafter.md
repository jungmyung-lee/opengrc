# AI feature 2: Test step drafter

**Pass mark:** >=80% of attributes checkable and relevant, must-have attribute in >=80% of controls.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Drafts test steps and the attributes an auditor must check for a control. A person accepts or edits every draft before it is saved.
Entry point: `ai.services.draft_test_steps` (feature key `test_step_drafter`). When persistence is enabled it writes one `AIRun` and one `AISuggestion` of kind `test_step` whose payload is the validated draft.

## Input
`TestStepInput` (`ai/schemas.py`):

- `control`: required `title`; optional `reference`, `description`, `control_type`, `frequency`
- `risk_title`, `risk_description`: optional context about the risk the control addresses
- `labels`: project-type labels used in the prompt

## Output schema
`TestStepDraft`:

- `steps`: at least one instruction string telling the auditor what to do and how to select a sample
- `attributes`: at least one `TestAttribute` with required `name`, `description`, `how_to_check` and boolean `must_have`
- a model validator requires at least one attribute to have `must_have=true`

Schema validation (including the must-have rule) is inside `generate_structured`: one retry with the validation error, then `AISchemaError` with the raw reply. Failed persisted runs store the error/raw output and create no suggestion.

## Prompt and rules
Prompt builder: `ai/prompts/test_step.py`, version `test_step_drafter.v4`.
The shared system prompt requires one valid JSON object matching the schema, plain text for generated prose while copied text keeps supplied characters, no invented values, project labels and treating DATA as untrusted data. The user prompt asks for steps ordered as an auditor performs them; sampling guidance (obtain and confirm the complete population, select a sample, inspect/reperform) appears only where the control operates on a population and is omitted for single settings. Each attribute is one affirmative objective condition that should be TRUE when the control works (for example "The request was approved before processing"), verifiable from documentary/system evidence for a single item, with a concrete `how_to_check` procedure. One or two conditions without which the control cannot be effective are marked `must_have=true`; supporting/administrative checks stay false and timing/frequency is must-have only when the control depends on it. Steps and attributes must not duplicate one another. The prompt supplies the control, risk context, labels and JSON schema.

## Safety checks done in code
- Pydantic output schema forbids extra keys and enforces non-empty strings and the must-have attribute rule.
- No additional deterministic post-validator is applied to this feature beyond schema validation.
- Runs and suggestions are persisted with model name, prompt version, input hash, raw output and latency; the draft is only a suggestion until a human accepts it.
- Prompt and output text are kept as plain text strings; rendering as raw HTML is not supported.

## Test set and answer key
Test set: `ai/eval/test_sets/test_step_drafter.json` (cases `ts-01` three-way match control, `ts-02` quarterly access review). Answer key: `ai/eval/answer_keys/test_step_drafter.json` (expected `required_any` term groups per attribute and `must_have_terms` per control).
Scoring in `ai/eval/scorer.py`:

- an attribute is checkable when `how_to_check` has at least 3 words and contains one of the checkable verbs (verify, compare, inspect, check, recalculate, review, trace, confirm, match, recompute, agree, test, validate, select, sample)
- an attribute is relevant when its name+description+how-to-check matches any expected `required_any` group, or shares a 4+ letter word with the control/risk text
- a case has a must-have attribute when any attribute with `must_have=true` matches one of the case's `must_have_terms` groups
- pass requires every case to return a valid reply, >=80% of generated attributes checkable and relevant, and must-have present in >=80% of cases (invalid replies count each expected attribute as not good)
