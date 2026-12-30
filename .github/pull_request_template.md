PR title: Harden AI legacy reconciliation and Membership actor contracts

## What and why
Follow-up to the AI foreign-key alignment, making legacy data safe to migrate and the async task contract match the Membership-backed actor model:

- Added legacy reconciliation to `ai/migrations/0003_ai_foreign_keys.py` before the FK schema changes:
  - Maps legacy `AIRun.requested_by_id` User ids to that user's `Membership` in the run organization, with Membership-id fallback and unique-membership organization inference.
  - Deletes unresolvable `AIRun` rows together with their `AISuggestion` rows.
  - Reconciles suggestion actors Membership-first in the run organization, then User-id fallback, then `NULL`.
  - Flushes deferred PostgreSQL constraints before altering tables to avoid pending-trigger errors during the migration.
- Updated the queue/task contract so `enqueue_ai_feature` and `run_ai_feature` take `requested_by_membership_id` instead of a User id.
- Added Membership validation in `ai/services.py` so User ids and cross-organization Membership ids are rejected before creating or queueing an `AIRun`.
- Added migration and validation tests, updated existing AI tests to use Membership ids, and documented the Membership actor/task contract in `docs/architecture.md` and `docs/backend-contracts.md`.
- Clarified the `AIRun.requested_by` Membership semantics in the model docstring.

## How I tested it
- Definition of done: full suite against the Docker Compose PostgreSQL database:
  - `.\.venv\Scripts\python.exe -m pytest -q` → **254 passed, 163 subtests passed**.
- Migration tests cover valid User→Membership conversion, organization inference, Membership fallback, unresolvable-run cleanup, suggestion `NULL` fallback, and re-applying the migration.
- Task/service tests cover rejecting User ids and cross-organization Membership ids for both `enqueue_ai_feature` and `run_ai_feature`.
- `ruff check ai apps` and `ruff format --check ai apps` passed.
- `manage.py check` and `manage.py makemigrations --check --dry-run` passed.

## Checklist
- [ ] I merged the latest `main` into my branch right before opening / merging this PR
- [x] `make lint` and `make test` pass locally (equivalent ruff + pytest commands above)
- [x] No secrets, `.env` files or real data in the diff
- [x] Model changes: the migration is included, the legacy reconciliation strategy is documented, and no already-on-`main` migration was edited
- [ ] `make seed` still works (if I touched models or seed data)
- [x] AI changes: tests mock Groq; nothing calls the real API
- [x] Docs updated if behaviour changed
