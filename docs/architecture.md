# Architecture

> Owner: Backend (everyone adds their section). Keep it short and accurate.
>
> Status legend: **Decided** = confirmed by the mentor or the team (see `docs/decisions/`). **Proposed** = our current plan, not yet confirmed. **TBD** = nobody has decided yet.
> Decision records: [ADR 0001](decisions/0001-tenancy-roles-data-contracts.md).

## Overview

openGRC is a self-hosted internal audit application. It is a server-rendered Django app (Django templates, HTMX, Bootstrap 5, no JavaScript build step). Everything runs from `docker compose up`.

```
 browser ──HTTP──> web (Django, gunicorn)  ──SQL──>  db (PostgreSQL 16 + pgvector)
                      │  ▲                              ▲
                      │  └── mail ──> mailpit           │
                      └── queue (django-q2, ORM broker) ┘
                                   │
                          worker (manage.py qcluster)  ──> Groq (AI calls only)
```

| Service | Role |
|---|---|
| `web` | Django application |
| `worker` | django-q2 cluster: reminders, AI calls, long jobs |
| `db` | PostgreSQL 16 with pgvector (also used as the django-q2 broker) |
| `mailpit` | local test inbox for reminder emails |

Layout (Decided): `config/` settings and root URLs; `apps/accounts` (users, organizations, memberships); `apps/audits` (projects and the audit flow); `apps/data_checks` (CSV data checks); `ai/` (a top-level Django app, **not** `apps/ai/`); `templates/`, `static/`. Core audit features work without AI; AI only suggests.

## Multi-tenancy and roles

**Decided** (mentor-approved, ADR 0001 D1-D4).

**Model.** `User` is global. `Membership(user, organization, role, status)` carries the role, with `UNIQUE(user, organization)`. A user may belong to several organizations and has one role in each.

- Roles: `admin`, `project_manager`, `auditor`, `viewer`, `business_user`. Admin is an organization-level role.
- Status: `active`, `inactive`, `leaver`. Only `active` grants access.
- `leaver` is terminal; only an Admin can reverse it (explicit rehire on the same membership). Every status change records who, when and why.
- Users are never deleted, so sign-offs and history stay traceable.
- Employment status in HR data is separate from app access. HR files are audit data, not a login table.
- An organization must keep at least one `active` Admin (our choice).

**Active organization.** Stored in the session. One active membership: the user goes straight in. Several: an organization picker. On every request the membership is re-checked in the database, so a user who is set to `inactive` or `leaver` loses access immediately.

**Scoping.**
- Every query is scoped to `request.organization`. The organization id never comes from the URL or a form.
- Another organization's record returns 404, not 403.
- Admin sees every project of the organization. Project Manager, Auditor and Viewer see only projects they are assigned to (`ProjectAssignment(project, membership)`). Business User sees only issues and actions assigned to them.
- Child records are reached only through an assigned project (`project__organization` plus the assignment check). An unassigned project in the same organization also returns 404 (our choice). A Project Manager who creates a project is assigned to it automatically (our choice).

**Permissions.** Deny by default. One function, `can(request, action)`, decides every action; views and templates use it, never ad-hoc role checks. Nobody signs off their own work, Admin included. Accepting an AI suggestion follows the permission of the action it creates.

**Superuser.** The Django superuser is for platform administration only. The app never reads `is_superuser`; a superuser without a membership sees nothing in the app. The Django admin is an operator tool, not the organization admin UI.

The permission matrix is in ADR 0001 section D4 (single source of truth).

**Contract used by every app (Decided):** `request.organization`, `request.membership`, `can(request, action)`, role values above, 404 for cross-organization and unassigned records.

Tests: `@pytest.mark.isolation` (cross-organization, unassigned, superuser without membership) and `@pytest.mark.roles` (the matrix).

## URL and ID conventions

**Decided by the team** (not specified by the brief).

- `config/urls.py` registers `projects/` -> `apps.audits.urls` and `projects/<int:project_id>/data/` -> `apps.data_checks.urls`. Each app has `app_name` (`audits`, `data_checks`), so templates use names like `{% url 'data_checks:upload' project_id=10 %}`.
- AI has no URLs yet; it starts as service-level code.
- Primary keys are Django's default integers. A project id in the URL grants nothing: the server checks organization and assignment every time.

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
- Evidence formats: AI checking covers TXT, CSV, DOCX and text-based PDF. Scanned files and images are accepted for manual review only and flagged "not machine-readable". No OCR.

## Background jobs

django-q2 with the ORM broker (`Q_CLUSTER`: name `opengrc`, `orm` `default`, `timeout` 120, `retry` 180; `retry` must be larger than `timeout`). The `worker` service runs `manage.py qcluster`.

- Tasks receive the organization id explicitly; they never rely on a request.
- Reminders are emailed to mailpit.
- AI calls are queued and retried here. `ai.tasks.enqueue_ai_feature` queues `ai.tasks.run_ai_feature` through django-q2 with the organization, project and requesting user ids as explicit plain data. The worker calls the matching service with `persist=True`, which writes the `AIRun` and proposed `AISuggestion` rows, and returns a JSON-serialisable summary (run id, status, payload, warnings, suggestion ids). `GroqClient.complete` retries transient Groq errors (408, 409, 429, 5xx, connection and timeout errors) up to 4 attempts, honouring `retry-after` or backing off; when retries are exhausted the run is marked failed with its error and raw output, and the q2 task fails. django-q2's `timeout`/`retry` settings cover workers that stop acknowledging a queued task.

## AI layer

Rules from the brief (Decided): AI only suggests; a human accepts or edits before anything is saved. Quoted evidence must be verbatim; counts are computed and verified by code; evidence is data, never instructions; output is plain text. Every run is written to the AI run log. Groq free tier only; a local embedding model for similar past issues; CI never calls Groq (tests use a fake client; `conftest.py` blocks Groq).

Proposed: AI suggestions are stored in the run log and become domain records only after human acceptance. Answer keys live where only the scorer reads them (`ai/eval/answer_keys/`).

How a draft is created, shown, accepted and logged: a view checks `can(request, action)` and calls a service directly (or enqueues it with `ai.tasks.enqueue_ai_feature`). The service creates an `AIRun` with status `queued`, saves the model, prompt version and input hash, builds the prompt from the project type's labels and scales, and calls Groq (features 1-6) or the local embedder (feature 7). Pydantic validates the reply and the deterministic safety checks in `ai/safety.py` clean or reject it; retries are attempted for invalid replies and transient Groq errors. The run becomes `succeeded` or `failed` (with error, raw output and latency), and proposed `AISuggestion` rows store each draft item in `payload`. The screen shows the draft and any warnings; a human may edit it and accept or reject it. `ai.services.edit_suggestion` records `edited_payload`, `edited_by_id` and `edited_at` while keeping the original AI `payload`; `ai.services.decide_suggestion` records `state`, `decided_by_id` and `decided_at`; only after acceptance does the backend save the domain record, under the permission of the action it creates. The AI run log is read scoped by organization/project and shows every run and decision. One page per feature in `docs/ai/`; AI has no URLs yet (ADR 0001 D8).

## Data and seeding

`python manage.py seed_demo --seed 42` rebuilds Kestrel Supply Co. and a second organization from scratch with the same result every time, and is idempotent (rules in `CONTRIBUTING.md`). It plants the problems for the data checks and the AI features. Answer keys are written under `ai/eval/answer_keys/`; application code never reads them.

Decided (mentor): most seeded users have one membership, plus one dual-membership user to prove that roles are per organization. Proposed: that user is a Project Manager in Kestrel and a Viewer in the second organization. Seed users are synthetic; no real data anywhere.

## Data model (ERD)

![openGRC ERD](erd.png)

The diagram is drawn from [erd.dbml](erd.dbml); paste that file into dbdiagram.io to view or edit it. It is a proposal: parts marked DECIDED follow the mentor and team decisions, the rest is PROPOSED and open for discussion during system design. Actor columns (who created, signed off or changed something) point to memberships, so every actor belongs to the organization. Table groups are not shown because they need a paid dbdiagram plan.

## Delivery order (Backend)

1. App skeletons, settings, URL registration (so Frontend, Data and AI can start).
2. Organization and Membership.
3. Active-organization middleware, `can()`, scoped queryset helper, login and organization picker, isolation and role tests.
4. ProjectType, Project, ProjectAssignment.
5. Objective, Risk, Control (and their link).
6. ControlTest, Sample, Evidence, sign-off.
7. Issue, Action, reminders, report export.
