# ADR 0001: Tenancy, roles, project scoping and data contracts

Status: D1-D7 accepted (D1-D6 approved by the mentor on 2026-12-21; D7 agreed by the team and acknowledged by the mentor with a thumbs-up on 2026-12-22, after he called it a design trade-off with no right or wrong answer). D8 decided by the team on 2026-12-22. Implementation in progress.
Owners: Backend (models, permissions), Data (CSV contracts, checks, seed), AI (evidence readability), Frontend (screens).

## 1. Context

The brief does not say whether a user may belong to several organizations, who may see which project, who uploads data, or which CSV columns exist. The mentor approved D1-D6 and acknowledged D7. Where nobody outside the team decided, the text says "our choice" so it can be challenged.

## 2. Decisions

### D1. Users, memberships and status

- `User` is global. `Membership(user, organization, role, status)` carries the role. `UNIQUE(user, organization)`: one role per organization.
- Roles: `admin`, `project_manager`, `auditor`, `viewer`, `business_user`.
- Status: `ACTIVE`, `INACTIVE`, `LEAVER`. Only `ACTIVE` grants access.
- `LEAVER` is terminal. Only an Admin can reverse it. Our choice: the reversal is an explicit "rehire" on the same membership, and Admin changes are logged (who, when, why).
- Users are never deleted, so sign-offs and history stay traceable.
- Employment status (HR data) is separate from app access. HR files are audit data, not a login table.
- Our choice: an organization must always keep at least one ACTIVE Admin; the last one cannot be set INACTIVE or LEAVER.
- The active organization is stored in the session. One active membership: direct entry. Several: picker.

### D2. Tenant scoping and superuser

- Every query is scoped to `request.organization`. The id never comes from the URL or the body. The membership is re-checked in the database on every request.
- Another organization's record returns 404 (not 403).
- Django superuser is for platform administration only. The app never consults `is_superuser`; `can()` and every queryset ignore it. A superuser without a membership sees nothing in the app. This needs an `isolation` test.
- Django admin is an operator tool, not an organization admin UI.

### D3. Project scoping (assignment)

- Admin sees every project of the organization.
- Project Manager, Auditor and Viewer see only projects they are assigned to (`ProjectAssignment(project, membership)`).
- Business User sees only issues and actions assigned to them (assignee is a membership). No access to projects, risks, controls or tests.
- Everything below a project (objectives, risks, controls, tests, samples, evidence, issues, actions, data uploads, reports) is reachable only through an assigned project, via `project__organization` and the assignment check.
- Our choice: an unassigned project inside the same organization also returns 404, so existence does not leak.
- Our choice: a Project Manager who creates a project is assigned to it automatically.

### D4. Role permissions

Y = allowed. "Own" = only assigned items. Admin has everything in its own organization, but nobody signs off their own work (Admin included). Every check is server-side. Accepting an AI suggestion follows the permission of the action it creates.

| Action | Admin | PM | Auditor | Viewer | Business User |
|---|---|---|---|---|---|
| Manage users, memberships, settings | Y | - | - | - | - |
| Manage project types | Y | - | - | - | - |
| View projects, audit records, reports (assigned projects) | Y (all) | Y | Y | Y | - |
| Create projects / assign team | Y | Y | - | - | - |
| Plan objectives | Y | Y | - | - | - |
| Draft / manage risks and controls | Y | Y | Y | - | - |
| Upload CSV and run the six checks (Data tab) | Y | Y | Y | - | - |
| Perform tests / upload test evidence | Y | - | Y | - | - |
| Write issues | Y | - | Y | - | - |
| Review issues / approve sign-offs | Y | Y | - | - | - |
| Create actions / assign owners | Y | Y | Y | - | - |
| Verify fix / close actions | Y | Y | Y | - | - |
| Export reports | Y | Y | Y | Y | - |
| View issues and actions | Y (all) | Y | Y | Y | Own |
| Reply / upload supporting evidence on actions | Y | - | - | - | Own |
| Update assigned actions | Y | - | - | - | Own |
| View AI run log / change history | Y | Y | Y | - | - |

Business Users upload supporting evidence only, never audit datasets.

### D5. Data tab, samples and data checks

- One Data tab per project. Admin, PM and Auditor upload CSVs and run the six checks.
- A flagged record is a candidate, not a finding. A check run is stored with its input file hash, parameters and counts.
- A sample can come from flagged records, random selection or manual selection. Each sample records its source (`flagged`, `random`, `manual`). Our choice: random selection takes a seed that is stored on the sample, so it can be reproduced.
- Control 1:N Control Test 1:N Sample 1:N Evidence.

### D6. Evidence handling

- AI evidence checking covers TXT, CSV, DOCX and text-based PDF.
- Scanned PDFs and images are accepted for manual review only, flagged "not machine-readable" (`evidence.readability`: `machine_readable` or `manual_review_only`). No OCR.
- Evidence is data, never instructions. Downloads go through org-checked views, never raw `/media`.

### D7. CSV validation (team decision, mentor acknowledged, 2026-12-22)

- A file that contains all required columns is accepted even if it has extra columns or a different column order. Extra columns are ignored by the data checks.
- A file with missing required columns, an incompatible schema or invalid data types is rejected with clear validation errors.
- A file that fits the schema but contains audit anomalies (duplicate payments, missing approvals, leavers with active access) is accepted and flagged by the rule-based checks.
- We do not support arbitrary CSV schemas or automatic column mapping.
- Our choice (details): header names are compared after trimming spaces, ignoring case and a leading BOM. Columns that can legitimately be empty (`approved_by`, `approved_date`, `paid_date`, `termination_date`, `last_login_date`) accept blank values. A file with any invalid value is rejected as a whole, with the first 20 problems listed with row numbers; nothing is partly saved.

### D8. URL and key conventions (team decision, 2026-12-22)

- `config/urls.py` registers `projects/` -> `apps.audits.urls` and `projects/<int:project_id>/data/` -> `apps.data_checks.urls`. Each app has `app_name` (`audits`, `data_checks`). No AI URLs yet. ADR 0002 (proposed) moves these routes under `/api/`; this decision then fixes the resource layout, not the URL prefix.
- Primary keys are Django's default integers. An id in a URL grants nothing; organization and assignment are always checked on the server.

## 3. Data contracts (our definitions, mentor: "define the schemas yourselves")

Four files cover the six checks. Invoices and purchase orders are optional and not required by any check. Templates are downloadable; headers are validated on upload with clear errors (rules in D7). Bad uploads (missing header, wrong encoding, empty file, oversized file, bad dates or numbers) fail cleanly with row-level messages and never crash. `seed_demo --seed 42` is the main path; evaluators may also upload their own files.

Person fields (`entered_by`, `approved_by`) hold an `employee_id`, so the same-person check compares ids. Dates are ISO `YYYY-MM-DD`.

| File | Required columns |
|---|---|
| `payments.csv` | payment_id, vendor_id, invoice_ref, amount, entered_by, entered_date, approved_by, approved_date, paid_date |
| `vendors.csv` | vendor_id, vendor_name, status |
| `hr_employees.csv` | employee_id, full_name, department, employment_status, termination_date |
| `system_access.csv` | account_id, employee_id, system, access_status, last_login_date |
| `invoices.csv` (optional) | invoice_ref, vendor_id, amount, invoice_date |
| `purchase_orders.csv` (optional) | po_number, vendor_id, amount, po_date |

| Check | Input | Rule (first version) |
|---|---|---|
| Duplicate payments | payments | same vendor_id + invoice_ref + amount appears more than once |
| Unknown vendors | payments, vendors | payment vendor_id not in vendors |
| Same-person entry and approval | payments | entered_by equals approved_by |
| Paid before approved | payments | paid_date earlier than approved_date, or paid_date present while approved_date is blank (our choice) |
| Split purchases | payments | same vendor and same entered_by within N days, each amount below a limit, total above it (limit and N are parameters) |
| Leavers with active access | hr_employees, system_access | employment_status is leaver and access is active, or last login after termination_date |

Flagged records store the row number and record key. Checks are pure Python functions, unit-tested against the seed answer keys. Answer keys are read only by the scorer.

### Our choices for the first version (Data, 2026-12-31; open to challenge)

The brief and the mentor leave these open. The code in `apps/data_checks/` follows them, and each one is a constant or a parameter that is cheap to change.

| Topic | Choice |
|---|---|
| Limits | 5 MB per file, at most 50,000 data rows. Larger files are rejected before parsing. |
| Encoding and format | UTF-8 (a BOM is fine), comma separated, quotes allowed, CRLF or LF. Row numbers follow a spreadsheet: the header is row 1 and blank lines still count. A header-only or empty file is rejected. |
| Dates and amounts | Dates are strict `YYYY-MM-DD`. Amounts are plain decimals (`1250.00`, no thousands separators, at most 6 decimals); zero and negative amounts are valid numbers. |
| Choice columns | `vendors.status`: `active` or `inactive`. `hr_employees.employment_status`: `active`, `inactive` or `leaver` (the same words as the membership statuses; `inactive` is for example on leave). `system_access.access_status`: `active` or `disabled`. Letter case is ignored. |
| Blank values | Only the five columns named in D7 may be blank. Any other blank is an invalid value. |
| Duplicate ids inside a file | Accepted, because they are not a schema problem (duplicate payments are what check 1 looks for). |
| Which upload is used | The newest accepted upload of each file type in the project. |
| Id matching | Vendor, employee and invoice ids are trimmed and compared ignoring letter case. |
| Where a flag points | At a row of the check's main file: payments for checks 1 to 5, system access for check 6. Check 1 flags every row of a duplicate group. |
| Split purchases | Defaults: limit 10,000 and N = 7 days. Only payments with `0 < amount < limit` count. Two or more such payments to one vendor entered by one person flag when their entry dates are at most N days apart (last minus first) and their total is above the limit. A total equal to the limit is not flagged. |
| Leavers | An employee is a leaver when `employment_status` is `leaver` or a termination date is given; `inactive` is not a leaver. An account is flagged when its employee is a leaver and the account is `active`, or when its last login is after the termination date. If an employee appears twice in the HR file, the last row wins. Accounts of unknown employees are not flagged here. |
| Demo data | `apps/data_checks/demo_data.py` generates the four files with Python's `random.Random` and a fixed 2026 period (no clock, no extra packages). Each organization gets 5 duplicate pairs, 4 unknown-vendor payments, 4 same-person payments, 4 paid-before-approved payments, 3 split clusters of 3 payments and 6 leaver accounts, and the answer key lists exactly these rows (`ai/eval/answer_keys/data_checks.json`). The `seed_demo` command that loads them comes in a later PR. |

## 4. Consequences and open implementation items

- New models: ProjectAssignment, DataUpload, DataCheckRun, FlaggedRecord, Sample (with source and seed), Evidence (with machine-readability flag). Organization and Membership (with status and role history) are already implemented.
- Contract names to freeze in `docs/architecture.md`: `request.organization`, `request.membership`, `can(request, action, resource=None)`, role values, 404 for cross-org and unassigned.
- Required tests (markers): `isolation` (cross-org, unassigned, superuser without membership), `roles` (matrix above), `seed` (`--seed 42` is deterministic).
- Still to decide: whether `pypdf` is the PDF text extractor. The CSV size limit and the split-purchase defaults are set in the table above.
- Project types, the Risk-Control link and sign-off design are covered in `docs/architecture.md` and are still proposals until Backend confirms them.
