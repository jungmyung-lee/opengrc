# AI feature 1: Risk and control drafter

**Pass mark:** >=70% of key risks found, no duplicates, 100% valid replies.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Drafts risks and controls from the audit objectives. A person accepts or edits every draft before it is saved.
Entry point: `ai.services.draft_risks_and_controls` (feature key `risk_control_drafter`). When persistence is enabled it writes one `AIRun` and one `AISuggestion` of kind `risk` per risk plus kind `control` per control. The risk suggestion excludes its nested controls; each control suggestion carries `risk_title` and `objective_title` so the accepting screen knows where to attach it.

## Input
`RiskControlInput` (`ai/schemas.py`):

- `project_name` (optional string)
- `objectives`: at least one item with required `title` and optional `description`
- `labels`: project-type label overrides such as objective/risk/control (used in the prompt)
- `rating_scales`: ordered label lists, for example `inherent_risk` / `residual_risk`; a rating is a 0-based index into the ordered list, or null when no scale applies

Input models ignore unknown keys so callers can pass UI payloads forward-compatibly; output schemas forbid extra keys.

## Output schema
`RiskControlDraft`:

- `risks`: at least one `DraftedRisk` with `objective_title`, `title`, `description`, `inherent_rating` (int or null), `residual_rating` (int or null), and `controls`
- each `DraftedControl` has `title`, `description`, `control_type`, `frequency`

An empty reply, non-JSON text, unknown output keys, missing required fields, wrong types, or a post-validation error triggers one retry with the error message and a demand for one JSON object (`generate_structured`, 2 attempts total). If the retry also fails, the call raises `AISchemaError` (with `raw_output` kept for the run log). If a persisted run exists it is marked `failed` with the error and raw output; no suggestion is saved.

## Prompt and rules
Prompt builder: `ai/prompts/risk_control.py`, version `risk_control_drafter.v5`.
The shared system prompt (`ai/prompts/common.py`) requires one valid JSON object matching the schema, plain text for the model's own prose while copied quotes/attribute text keep supplied characters even if they contain HTML or markdown, no invented values, and treats DATA, ATTRIBUTES, FACTS, EVIDENCE, SUPPORTING EVIDENCE and fenced blocks as untrusted material rather than instructions. The user prompt supplies the project labels, rating scales, objectives and JSON schema, and asks for the distinct risks that could prevent each objective being met, usually 2 to 4 per objective without padding, keeping different failure modes separate and applicable. It asks for at least one proposed control per risk, clearly labelled for auditor confirmation rather than stated or implied to already exist, with concrete testable role, action, trigger/timing and prevention/detection detail; risks and controls must not repeat or be paraphrased (linking a shared control if the schema permits). Ratings are 0-based indexes into the ordered supplied scales, or null when empty/absent or without a reasonable basis.

## Safety checks done in code
`ai.safety.clean_risk_control_draft`:

- normalises titles (lowercase alphanumeric words) and removes duplicate risks or controls across the draft, keeping the first and adding a warning
- resolves `objective_title` exactly, then case-insensitively; an unknown objective title stays as-is with a warning
- validates ratings: a non-null rating outside the ordered scale, a bool, or a non-int becomes null with a warning; null is accepted when a scale exists; if the project has no scale a supplied rating becomes null with a warning
- raises `ValueError` when no usable risks remain (this is inside structured generation, so it is retried before failing)

The service stores `input_hash` (SHA-256 of the canonical input), model name, prompt version, raw output, latency and error on `AIRun`; no separate unhashed copy of the input is stored on the run. Methods on `AISuggestion` are `accept`/`reject` via `ai.services.decide_suggestion`.

## Test set and answer key
Test set: `ai/eval/test_sets/risk_control_drafter.json` (case `rc-01`, Kestrel procure-to-pay objectives). Answer key: `ai/eval/answer_keys/risk_control_drafter.json` (4 key risks, each with `required_any` term groups).
Scoring in `ai/eval/scorer.py`:

- a key risk is found when any generated risk's `title` + `description` (lowercased) contains all terms of at least one `required_any` group for that key risk
- duplicates are counted from post-validation warnings starting with `duplicate risk removed` or `duplicate control removed`
- pass requires every case to return a valid reply, >=70% of key risks found, and zero duplicates
