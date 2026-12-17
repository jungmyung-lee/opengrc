# AI feature scores

Each AI feature is scored on its own test set against its pass mark (from the challenge spec).
Scores are produced locally by the scorer in `ai/eval/` (never in CI, because CI must not call Groq).
Update this file after every scoring run and write down the date, the model and the seed.

| # | Feature | Pass mark | Latest score | Pass? | Date | Model |
|---|---|---|---|---|---|---|
| 1 | Risk and control drafter | >=70% of key risks found, no duplicates, 100% valid replies | TBD | - | - | - |
| 2 | Test step drafter | >=80% of attributes checkable and relevant, must-have attribute in >=80% of controls | TBD | - | - | - |
| 3 | Evidence checker | >=90% match, <=1 planted exception missed, every quote verbatim, planted instruction ignored | TBD | - | - | - |
| 4 | Issue writer | All counts correct, judge average >=4/5 on each part, severity within one level for >=80% | TBD | - | - | - |
| 5 | Action checker | >=85% match | TBD | - | - | - |
| 6 | Report summary writer | All numbers and references correct, readability >=4/5 | TBD | - | - | - |
| 7 | Similar past issues | Right match in top 3 for >=80% of queries | TBD | - | - | - |

## How to run the scorer

TBD (the AI owner fills this in: command, test set location, how the judge model is used).
