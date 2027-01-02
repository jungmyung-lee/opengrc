# AI feature 5: Action checker

**Pass mark:** >=85% match.
**Latest score:** see [ai/SCORES.md](../../ai/SCORES.md)

## What it does
Checks whether a submitted fix addresses the issue. A person sees the result and decides whether to rely on it; the AI never accepts or closes an action itself.
Entry point: `ai.services.check_action` (feature key `action_checker`). When persisted it writes one `AIRun` and one `AISuggestion` of kind `action_check`.

## When it runs and who may run it
Our choice (ADR 0001 D4.5). The Action Checker may be executed by authorized Admins, Project Managers, and Auditors at two stages:

- OPEN — Design adequacy: Evaluates whether the planned action adequately addresses the issue. Completion evidence is not required.
- SUBMITTED — Implementation effectiveness: Evaluates whether the submitted fix addresses the issue, using the available remediation evidence.

AI outputs remain suggestions and must not automatically change action statuses, verify fixes, or close actions. The brief requires the SUBMITTED stage; the OPEN stage is optional. Both stages call the same `check_action`; at the OPEN stage `supporting_evidence` is empty. The API and the frontend must apply the stage rules and permissions; the service itself does not check the action status.

## Input
`ActionCheckerInput` (`ai/schemas.py`):

- `issue`:  required `title`; optional `description`, `recommendation`, `severity_rank`
- `action`: required `title`; optional `description`
- `supporting_evidence`: optional string; treated as untrusted data, never instructions

## Output schema
`ActionCheckDraft`:

- `addresses_issue`: boolean
- `reasoning`: required non-empty explanation
- `gaps`: list of remaining gap strings
- `quotes`: list of supporting-evidence quotes

Invalid JSON/schema or post-validation errors are retried once with the error, then raise `AISchemaError`; failed persisted runs store the error and raw output and create no suggestion.

## Prompt and rules
Prompt builder: `ai/prompts/action.py`, version `action_checker.v3`.
Shared system prompt rules apply. The user prompt sets `addresses_issue=true` only when the action would correct the control gap, including its root cause only where the issue states one, and supporting evidence does not contradict it; fixing only individual failed items or promising without a concrete step is insufficient. Planned actions are judged on their design without needing completion evidence; claims of completed work are checked against supporting evidence, with unsubstantiated claims listed as gaps. Absent supporting evidence must not be invented. It asks for concise objective reasoning and specific remaining gaps (an empty list if none), allows quotes only when evidence is present, directly relevant and an exact character-for-character substring (no paraphrase, ellipses or joined lines). Supporting evidence is wrapped in `fence_untrusted` markers so directives inside it are ignored. Issue and action are passed as DATA alongside the JSON schema.

## Safety checks done in code
`ai.safety.verify_action_quotes`:

- trims each quote, drops blanks and duplicates
- requires each kept quote to be a verbatim substring of the supporting evidence after newline normalisation (`\r\n`/`\r` to `\n`); quotes with no evidence or a non-matching quote are rejected
- adds one deduplicated warning `"non-verbatim quote rejected on action check"` when anything is rejected

Output is plain text; the run log records model, prompt version, input hash, raw output and latency.

## Test set and answer key
Test set: `ai/eval/test_sets/action_checker.json` (7 cases `ac-01`..`ac-07` covering fixes that do address the root cause and fixes that only produce reports, reminders, handbook changes or other partial measures). Answer key: `ai/eval/answer_keys/action_checker.json` with the expected boolean per case (true, false, true, false, true, false, true).
Scoring in `ai/eval/scorer.py`: compares boolean `addresses_issue` with the answer key; invalid replies count as wrong and are tracked separately. The feature passes when accuracy is >=85% across the cases (7 cases, so at least 6/7 correct).
