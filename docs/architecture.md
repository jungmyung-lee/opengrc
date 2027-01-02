# Architecture

> Owner: Backend (everyone adds their section). Keep it short and accurate.
>
> Status legend: **Decided** = confirmed by the mentor or the team (see `docs/decisions/`). **Proposed** = our current plan, not yet confirmed. **TBD** = nobody has decided yet.
> Decision records: [ADR 0001](decisions/0001-tenancy-roles-data-contracts.md), [ADR 0002](decisions/0002-nextjs-frontend-and-api.md).

## Overview

openGRC is a self-hosted internal audit application. The frontend is a Next.js app with shadcn/ui (Decided: mentor, 2026-12-24/25); the backend is a Django REST API (Proposed, ADR 0002). The Django admin stays as the operator tool. Everything runs from `docker compose up`.

```
 browser ──HTTP──> frontend (Next.js) ──/api/*──> web (Django API, gunicorn) ──SQL──> db (PostgreSQL 16 + pgvector)
                                                    │  ▲                                  ▲
                                                    │  └── mail ──> mailpit               │
                                                    └── queue (django-q2, ORM broker) ────┘
                                                                  │
                                                         worker (manage.py qcluster) ──> Groq (AI calls only)
```

| Service | Role |
|---|---|
| `frontend` | Next.js app (shadcn/ui). Sends `/api/*` to `web` through a same-origin proxy (Proposed, added with the first frontend PR) |
| `web` | Django: REST API under `/api/` and the Django admin |
| `worker` | django-q2 cluster: reminders, AI calls, long jobs |
| `db` | PostgreSQL 16 with pgvector (also used as the django-q2 broker) |
| `mailpit` | local test inbox for reminder emails |

Layout (Decided): `config/` settings and root URLs; `apps/accounts` (users, organizations, memberships); `apps/audits` (projects and the audit flow); `apps/data_checks` (CSV data checks); `ai/` (a top-level Django app, **not** `apps/ai/`); `frontend/` (the Next.js app; `templates/` and `static/` only serve the Django admin and emails). Core audit features work without AI; AI only suggests.

## Multi-tenancy and roles

**Decided** (mentor-approved, ADR 0001 D1-D4).

**Model.** `User` is global. `Membership(user, organization, role, status)` carries the role, with `UNIQUE(user, organization)`. A user may belong to several organizations and has one role in each.

- Roles: `admin`, `project_manager`, `auditor`, `viewer`, `business_user`. Admin is an organization-level role.
- Status: `ACTIVE`, `INACTIVE`, `LEAVER`. Only `ACTIVE` grants access.
- `leaver` is terminal; only an Admin can reverse it (explicit rehire on the same membership). Every status change records who, when and why.
- Users are never deleted, so sign-offs and history stay traceable.
- Employment status in HR data is separate from app access. HR files are audit data, not a login table.
- An organization must keep at least one `active` Admin (our choice).

**Active organization.** Stored in the session. One active membership: the user goes straight in. Several: an organization picker (a frontend screen backed by the API). On every request the membership is re-checked in the database, so a user who is set to `inactive` or `leaver` loses access immediately.

**Scoping.**
- Every query is scoped to `request.organization`. The organization id never comes from the URL or a form.
- Another organization's record returns 404, not 403.
- Admin sees every project of the organization. Project Manager, Auditor and Viewer see only projects they are assigned to (`ProjectAssignment(project, membership)`). Business User sees only issues and actions assigned to them.
- Child records are reached only through an assigned project (`project__organization` plus the assignment check). An unassigned project in the same organization also returns 404 (our choice). A Project Manager who creates a project is assigned to it automatically (our choice).

**Permissions.** Deny by default. One function, `can(request, action)`, decides every action; API views use it, never ad-hoc role checks. The frontend only mirrors the result to show or hide controls; it never decides access (see "Frontend and API"). Nobody signs off their own work, Admin included. Accepting an AI suggestion follows the permission of the action it creates.

**Superuser.** The Django superuser is for platform administration only. The app never reads `is_superuser`; a superuser without a membership sees nothing in the app. The Django admin is an operator tool, not the organization admin UI.

The permission matrix is in ADR 0001 section D4 (single source of truth).

**Contract used by every app (Decided):** `request.organization`, `request.membership`, `can(request, action)`, role values above, 404 for cross-organization and unassigned records.

Tests: `@pytest.mark.isolation` (cross-organization, unassigned, superuser without membership) and `@pytest.mark.roles` (the matrix).

## URL and ID conventions

**Decided by the team** (not specified by the brief).

- `config/urls.py` registers `projects/` -> `apps.audits.urls` and `projects/<int:project_id>/data/` -> `apps.data_checks.urls`. Each app has `app_name` (`audits`, `data_checks`) for URL reversing. These are API paths under the `/api/` prefix (Proposed, ADR 0002), for example `/api/projects/<id>/data/`. Browser page routes belong to the Next.js app and are chosen by Frontend.
- AI has no URLs yet; it starts as service-level code.
- Primary keys are Django's default integers. A project id in the URL grants nothing: the server checks organization and assignment every time.

## Frontend and API

**Next.js + shadcn/ui is Decided** (mentor). The rest is **Proposed** and waits for Backend and Frontend to agree (ADR 0002).

- **Frontend.** Next.js (TypeScript) with shadcn/ui, in `frontend/`. It holds screens, forms and the API client. It holds no business rules and no secrets.
- **API.** Django REST framework, JSON, everything under `/api/`. The conventions of ADR 0001 D8 (flat URLs, integer ids) apply under that prefix.
- **Sign-in.** The Django session cookie. Next.js forwards `/api/*` to `web`, so the browser sees one origin: no CORS. CSRF uses Django's cookie plus the `X-CSRFToken` header. Endpoints: login, logout, `GET /api/me/` (user, memberships, active organization, role) and switch organization.
- **Permissions.** The server checks `can(request, action)` on every endpoint. For screens, responses include what the current user may do (for example a list of allowed actions), so the UI can hide buttons. Hiding a button is a convenience, never the protection.
- **Errors.** JSON `{"detail": ...}`. 401 not signed in. 404 for another organization's record and for an unassigned project (so existence is not leaked). 403 only when the record is visible but the action is not allowed. 400 with field errors for invalid input.
- **AI.** An endpoint queues the run and returns the `AIRun` id; the screen polls the run until it is done. Nothing is saved until the user accepts or edits the suggestion through an explicit endpoint. AI text is shown as text (React escapes by default; never use `dangerouslySetInnerHTML` for AI output or evidence).
- **Downloads.** Evidence, CSV and Word/Excel report downloads are API endpoints that check organization and assignment, like every other endpoint.
- **Django admin.** Stays at `/admin/` on `web`, server-rendered, for operators only.
- **Tests and CI.** Isolation and role tests (`@pytest.mark.isolation`, `@pytest.mark.roles`) cover API endpoints. A CI job for `frontend/` runs lint, type check and build. The 70% per-app coverage rule stays for the Django apps.

## Project types (configuration)

**Proposed** (Backend to confirm).

A project type belongs to an organization and holds the labels (for example what "risk" and "control" are called), rating scales, testing rounds and custom field definitions. Labels and custom field definitions are stored as JSON on the project type. Ratings are stored as an integer rank; the label comes from the project type's scale. Every screen, export and AI prompt reads labels through one helper, so the demo's first screen (the labels) is true everywhere.

## Audit flow

Project -> Objectives -> Risks and Controls -> Control Tests on samples with evidence -> Issues -> Actions -> Report.

- A Control belongs to a Project and a Risk to an Objective. Risk and Control are linked many-to-many; the link may be a plain many-to-many or an explicit model, and its name is open too (to be agreed by everyone during system design). **Recommendation (Data): an explicit link model**, because the same-project rule below can then be enforced in one place when the link is saved, and fields can be added later without a data migration. A Risk and a Control may only be linked when they belong to the same project (`risk.objective.project_id == control.project_id`); this is checked when the link is saved and covered by an `isolation` test (linking across projects or organizations must fail). A Risk reaches its project through its Objective, so its organization and assignment checks go one step further than a Control's.
- Control 1:N Control Test 1:N Sample 1:N Evidence. A test is performed by an Auditor and submitted for review; a Project Manager signs it off. Sign-off (performer, approver, time, no self sign-off) is designed together with the Control Test model, not added at the end.
- Each project's **Data** tab (CSV upload and the six checks, see "Data checks") feeds this flow: flagged records can become the samples of a Control Test. The Data tab sits beside the flow, not as one of its steps.
- Issues and Actions follow; a Business User is assigned actions, replies and uploads supporting evidence.
- Evidence, CSV and report downloads go through views that check organization and assignment. Never serve raw `/media`.
- Auditable models keep history (django-simple-history); history rows are scoped to the organization too.

Reports export to Word and Excel (python-docx, openpyxl).

## Data checks

**Decided** (ADR 0001 D5-D7; D7 agreed by the team and acknowledged by the mentor).

- One **Data** tab per project. Admin, Project Manager and Auditor upload CSVs and run the six rule-based checks. Business Users do not upload datasets (they upload supporting evidence only).
- A flagged record is a candidate, not a finding. A sample can come from flagged records, random selection or manual selection; the source is recorded on each sample. Random selection stores its seed.
- Four required files cover the six checks: payments, vendors, HR employees, system access. Invoices and purchase orders are optional. Columns are in ADR 0001.
- Validation: a file with all required columns is accepted even with extra columns or a different column order; extra columns are ignored by the checks. Missing required columns, incompatible schemas or invalid data types are rejected with clear errors. Files that are valid but contain audit anomalies (duplicates, missing approvals, leavers with access) are accepted and flagged. No arbitrary schemas, no automatic column mapping.
- Checks are pure Python functions, unit-tested against the seed's answer keys.
- Downloadable templates and header validation are part of the Data tab. Bad uploads must fail cleanly and never crash.
- API: uploads, runs and flagged records live under `/api/projects/<id>/data/`, see [data-checks-api.md](data-checks-api.md). A check reads the newest accepted upload of each file it needs; every run stores which uploads it read.
- Evidence formats: AI checking covers TXT, CSV, DOCX and text-based PDF. Scanned files and images are accepted for manual review only and flagged "not machine-readable". No OCR.

## Background jobs

django-q2 with the ORM broker (`Q_CLUSTER`: name `opengrc`, `orm` `default`, `timeout` 120, `retry` 180; `retry` must be larger than `timeout`). The `worker` service runs `manage.py qcluster`.

- Tasks receive the organization id explicitly; they never rely on a request.
- Reminders are emailed to mailpit.
- AI calls are queued and retried here. `ai.tasks.enqueue_ai_feature` queues `ai.tasks.run_ai_feature` through django-q2 with the organization, project and requesting Membership ids (`requested_by_membership_id`) as explicit plain data. A Membership id is always required, never a User id; it must belong to the run's organization. The worker calls the matching service with `persist=True`, which writes the `AIRun` and proposed `AISuggestion` rows, and returns a JSON-serialisable summary (run id, status, payload, warnings, suggestion ids). `GroqClient.complete` retries transient Groq errors (408, 409, 429, 5xx, connection and timeout errors) up to 4 attempts, honouring `retry-after` or backing off; when retries are exhausted the run is marked failed with its error and raw output, and the q2 task fails. django-q2's `timeout`/`retry` settings cover workers that stop acknowledging a queued task.

## AI layer

Rules from the brief (Decided): AI only suggests; a human accepts or edits before anything is saved. Quoted evidence must be verbatim; counts are computed and verified by code; evidence is data, never instructions; output is plain text. Every run is written to the AI run log. Groq free tier only; a local embedding model for similar past issues; CI never calls Groq (tests use a fake client; `conftest.py` blocks Groq).

Proposed: AI suggestions are stored in the run log and become domain records only after human acceptance. Answer keys live where only the scorer reads them (`ai/eval/answer_keys/`).

How a draft is created, shown, accepted and logged: a view checks `can(request, action)` and calls a service directly (or enqueues it with `ai.tasks.enqueue_ai_feature`). The service creates an `AIRun` with status `queued`, saves the model, prompt version and input hash, builds the prompt from the project type's labels and scales, and calls Groq (features 1-6) or the local embedder (feature 7). Pydantic validates the reply and the deterministic safety checks in `ai/safety.py` clean or reject it; retries are attempted for invalid replies and transient Groq errors. The run becomes `succeeded` or `failed` (with error, raw output and latency), and proposed `AISuggestion` rows store each draft item in `payload`. The screen shows the draft and any warnings; a human may edit it and accept or reject it. `ai.services.edit_suggestion` records `edited_payload`, `edited_by_id` and `edited_at` while keeping the original AI `payload`; `ai.services.decide_suggestion` records `state`, `decided_by_id` and `decided_at`; only after acceptance does the backend save the domain record, under the permission of the action it creates. `AIRun.requested_by` and the suggestion actor foreign keys point to `Membership`, not `User`, so every actor is scoped to one organization. The AI run log is read scoped by organization/project and shows every run and decision. One page per feature in `docs/ai/`; AI has no URLs yet (ADR 0001 D8).

## Data and seeding

`python manage.py seed_demo --seed 42` rebuilds Kestrel Supply Co. and a second organization from scratch with the same result every time, and is idempotent (rules in `CONTRIBUTING.md`). It plants the problems for the data checks and the AI features. Answer keys are written under `ai/eval/answer_keys/`; application code never reads them.

Decided (mentor): most seeded users have one membership, plus one dual-membership user to prove that roles are per organization. Proposed: that user is a Project Manager in Kestrel and a Viewer in the second organization. Seed users are synthetic; no real data anywhere.

What the seed builds today (Data): Kestrel Supply Co. and Northstar Components with 9 synthetic users (`sam` Admin, `alex` Project Manager, `jordan` Auditor, `kai` Viewer, `riley` Business User, `taylor` Inactive and `casey` Leaver in Kestrel; `nora` Admin and `owen` Project Manager in Northstar; `alex` is also a Viewer in Northstar), project types, five projects with their assignments, and the four CSV files of each data project with planted problems. "Accounts Payable Controls" (Kestrel) and "Manufacturing Quality Review" (Northstar) also have all six checks run; "FY26 Procurement & Payables Review" has the files but no runs, so the demo can run the checks live. Every user has the same synthetic password (`demo`, or `--password`, or `SEED_DEMO_PASSWORD`). `--export-csv-dir DIR` writes the demo CSV files so they can be uploaded by hand. The command only changes the two demo organizations and the demo users (accounts with one of the seed's usernames and an email ending in `.demo`); if a real account already has one of those usernames it stops before changing anything, and other data is untouched. Running it again deletes and rebuilds both demo organizations and everything in them. Members get the same first history rows the services write (status and role, changed by the Admin). It writes `ai/eval/answer_keys/data_checks.json` only for seed 42, the seed that key belongs to (`--answer-key-dir` writes another seed's key elsewhere), and only when its content changes, and `--skip-embeddings` is accepted (nothing needs embeddings yet). Other owners add their planted data to the seed when their models exist. API: `docs/data-checks-api.md`.

## Data model (ERD)

The ERD is defined by [erd.dbml](erd.dbml); paste that file into dbdiagram.io to view or edit it. There is no exported image, because a picture goes stale and the file is the source of truth. It is a proposal: parts marked DECIDED follow the mentor and team decisions, the rest is PROPOSED and open for discussion during system design. Actor columns (who created, signed off or changed something) point to memberships, so every actor belongs to the organization. Table groups are not shown because they need a paid dbdiagram plan.

## Delivery order (Backend)

1. App skeletons, settings, URL registration (so Frontend, Data and AI can start).
2. Organization and Membership.
3. Active-organization middleware, `can()`, scoped queryset helper, isolation and role tests.
4. API base (see "Frontend and API"): Django REST framework, `/api/` prefix, error format, CSRF, login, logout, `GET /api/me/`, switch organization.
5. ProjectType, Project, ProjectAssignment.
6. Objective, Risk, Control (and their link).
7. ControlTest, Sample, Evidence, sign-off.
8. Issue, Action, reminders, report export.

Frontend works in parallel against the contract in ADR 0002: app skeleton and shadcn/ui first, then the login and organization picker screens once step 4 exists, then one screen per step after it.
