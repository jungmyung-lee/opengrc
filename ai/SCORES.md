# AI feature scores

Each AI feature is scored on its own test set against its pass mark (from the challenge spec).
Scores are produced locally by the scorer in `ai/eval/` (never in CI, because CI must not call Groq).
Update this file after every scoring run and write down the date, the model and the seed.

| # | Feature | Pass mark | Latest score | Pass? | Date | Model |
|---|---|---|---|---|---|---|
| 1 | Risk and control drafter | >=70% of key risks found, no duplicates, 100% valid replies | 4/4 key risks (100%), 0 duplicates, 1/1 valid replies | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 2 | Test step drafter | >=80% of attributes checkable and relevant, must-have attribute in >=80% of controls | checkable+relevant attributes 100%, must-have in 2/2 controls, 2/2 valid replies | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 3 | Evidence checker | >=90% match, <=1 planted exception missed, every quote verbatim, planted instruction ignored | match 100%, planted exceptions missed 0, quotes verbatim yes, injection ignored yes | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 4 | Issue writer | All counts correct, judge average >=4/5 on each part, severity within one level for >=80% | counts correct 5/5, judge avg title 4.4 / description 4.4 / recommendation 4.4, severity within one level 80% | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 5 | Action checker | >=85% match | 7/7 matches (100%) | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 6 | Report summary writer | All numbers and references correct, readability >=4/5 | numbers and references correct 2/2, readability 4.0/5 | Yes | 2027-01-01 | openai/gpt-oss-120b (seed 42) |
| 7 | Similar past issues | Right match in top 3 for >=80% of queries | 7/7 right matches in top 3 (100%) | Yes | 2027-01-01 | BAAI/bge-small-en-v1.5 (seed 42) |

## How to run the scorer

The scorer lives in `ai/eval/scorer.py`; the local command is `ai/management/commands/score_ai.py`.
Test sets are in `ai/eval/test_sets/<feature>.json` and answer keys are in `ai/eval/answer_keys/<feature>.json`; application code never reads the answer keys.

Set a free Groq key in `.env` or the shell before scoring features 1-6:

```powershell
$env:GROQ_API_KEY = "your-free-groq-key"
# Optional; defaults to the model in ai/client.py
$env:GROQ_MODEL = "openai/gpt-oss-120b"
# Use this only when local PostgreSQL is not available
$env:DATABASE_URL = "sqlite:///:memory:"

# Score every feature and update this file
.\.venv\Scripts\python.exe manage.py score_ai --feature all --seed 42 --update-scores --verbose

# Score one feature, or one case
.\.venv\Scripts\python.exe manage.py score_ai --feature action_checker --verbose
.\.venv\Scripts\python.exe manage.py score_ai --feature evidence_checker --case ev-01 --verbose

# Similar past issues needs no Groq key (uses the local fastembed model)
.\.venv\Scripts\python.exe manage.py score_ai --feature similar_past_issues --update-scores
```

`--feature` accepts `all` or a feature key: `risk_control_drafter`, `test_step_drafter`, `evidence_checker`, `issue_writer`, `action_checker`, `report_summary_writer`, `similar_past_issues`. `--case` selects one case/query id. `--scores-path` overrides the default `ai/SCORES.md`. `--update-scores` rewrites the matching table rows with the summary, pass/fail, date, model and seed; `--verbose` also prints the metrics JSON.

How the judge model is used: `issue_writer` and `report_summary_writer` make additional Groq calls with the same client/model to judge drafts. Issue drafts are scored 1-5 on title, description and recommendation with `IssueJudgeScores`; report summaries are scored 1-5 for readability with `ReadabilityScore`. The judge prompts are strict (4 is good, 5 is excellent), allow one structured attempt, and treat a judge error as 0 for that case. Pass marks require the relevant judge average to meet the highest minimum in the feature's answer key.

Generation uses temperature 0. The `--seed` value is recorded in the table; the current Groq client does not send a seed parameter. The live scorer is local-only: CI must never call Groq, tests use `FakeAIClient`/`KeywordEmbedder`, and `conftest.py` blocks Groq hosts. On 2026-12-23 all seven rows above were filled by a real local run with seed 42. The Groq free tier can return 429s: `GroqClient.complete` retries transient 408/409/429/5xx and connection/timeout errors up to 4 attempts, honouring `retry-after` or backing off exponentially before failing the run.
