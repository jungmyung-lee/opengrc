# Demo script (recorded, 20 minutes at most)

> Owner: whole team. Rehearse it on a **fresh seed** several times before recording.
> The spec's rules for the demo are fixed; everything else is for the team to decide.

## Fixed by the spec
- It runs the **full audit** on a **fresh seed**, start to finish, **no errors and no manual database fixes**.
- It **starts with the project type's labels**.
- It **ends with the report export**.
- It includes the **cross-organization "not found" check**.
- It includes the **AI run log**.
- Maximum length: **20 minutes**.

## Fresh start (before recording)
```bash
make reset        # wipes local data, rebuilds, runs: python manage.py seed_demo --seed 42
```

## Running order

| # | Step | What to show | Minutes |
|---|---|---|---|
| 1 | Project type labels | The labels, rating scales, testing rounds and custom fields of the project type (this must come first) | TBD |
| 2 | Project and objectives | Plan the audit | TBD |
| 3 | Risks and controls | AI draft: accept and edit it; the risk control matrix | TBD |
| 4 | Control tests | Test steps (AI draft), samples, evidence, evidence checker, sign-off | TBD |
| 5 | Data checks | Upload a CSV, show the six rule-based checks | TBD |
| 6 | Issues | Issue writer draft, severity, similar past issues | TBD |
| 7 | Actions | Action, submitted fix, action checker, reminders | TBD |
| 8 | Roles and isolation | Role limits; open a record of the other organization: "not found" | TBD |
| 9 | AI run log | Every AI call, who accepted or edited it | TBD |
| 10 | Report | Report summary draft, then the Word / Excel export (this must be last) | TBD |

Also visible somewhere: history and search.

## Notes for the recording
- Do a dry run with a stopwatch. Cut steps, not the fixed items above.
- If a step fails, fix the code, reset, and record again. Do not patch the database by hand.
