# ADR 0001: Tenancy, roles, project scoping and data contracts

Status: D1-D7 accepted (D1-D6 approved by the mentor on 2026-12-21; D7 agreed by the team and acknowledged by the mentor with a thumbs-up on 2026-12-22, after he called it a design trade-off with no right or wrong answer). D8 decided by the team on 2026-12-22. D4 was amended by the team on 2027-01-02 (D4.1 to D4.6; every row or rule marked "Our choice" is not mentor-approved and can be challenged). Implementation in progress.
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
- Admins can access all projects and their permitted child records (objectives, risks, controls, tests, samples, evidence, issues, actions, data uploads, reports) within the active organization. Project Managers, Auditors and Viewers can access permitted child records only through their actively assigned projects, via `project__organization` and the assignment check. Business Users do not need a Project Assignment to access their directly assigned Issues and Actions and their respective comments. They may access remediation evidence only for Actions directly assigned to them (the organization check still applies).
- Our choice: an unassigned project inside the same organization also returns 404, so existence does not leak.
- Our choice: a Project Manager who creates a project is assigned to it automatically.
- Our choice (2027-01-02): AI runs. A new user-initiated AI run needs a valid Project that the user can access, and a run that belongs to a project is read like that project's other records. `AIRun.project` is nullable (`on_delete=SET_NULL`) so existing AI records are kept. A run without a project is visible to Admin only (D4.1).

### D4. Role permissions

D4 was amended by the team on 2027-01-02. The roles and their duties come from the mentor's answer of 2026-12-21. The "Basis" column shows which rows follow the mentor and which are our choices; a rule that the brief itself requires is marked "Spec". Everything marked "Our choice" is not mentor-approved and can be challenged. Every check is server-side. Nobody signs off their own work (Admin included).

#### D4.1. Permission matrix

| Term | Meaning |
|---|---|
| All | Every record of the current active organization |
| Project | The projects assigned to the person and their child data (D3) |
| Own | The Issues or Actions directly assigned to the person (D3) |
| Y | Allowed in the current active organization |
| – | No permission |

**1. Organization and project management**

| Action | Admin | PM | Auditor | Viewer | Business User | Basis |
|---|---|---|---|---|---|---|
| Manage users, memberships, settings | All | – | – | – | – | Mentor |
| Manage project types | All | – | – | – | – | Mentor |
| View project types | All | All | All | All | – | Our choice |
| View projects and audit records | All | Project | Project | Project | – | Mentor |
| Create projects | Y | Y | – | – | – | Mentor |
| Manage projects | All | Project | – | – | – | Our choice |
| Assign project team | All | Project | – | – | – | Mentor |
| Create / update objectives | All | Project | – | – | – | Mentor |
| Draft / manage risks and controls | All | Project | Project | – | – | Mentor |

**2. Data checks and control testing**

| Action | Admin | PM | Auditor | Viewer | Business User | Basis |
|---|---|---|---|---|---|---|
| Upload CSV and run data checks | All | Project | Project | – | – | Mentor |
| View data uploads, check runs and flagged records | All | Project | Project | Project | – | Our choice (already built in the Data API) |
| Perform control tests | All | – | Project | – | – | Mentor |
| Upload test evidence | All | – | Project | – | – | Mentor |
| View / download test evidence | All | Project | Project | Project | – | Our choice |
| Approve / return test sign-offs | All | Project | – | – | – | Mentor |

**3. Issue management**

| Action | Admin | PM | Auditor | Viewer | Business User | Basis |
|---|---|---|---|---|---|---|
| View issues | All | Project | Project | Project | Own | Mentor |
| Create / edit issue drafts | All | – | Project | – | – | Mentor |
| Assign issue owners | All | Project | Project | – | – | Our choice |
| Formally review issues | All | Project | – | – | – | Mentor |
| Comment on issues | All | Project | Project | – | Own | Our choice |

**4. Action and remediation management**

| Action | Admin | PM | Auditor | Viewer | Business User | Basis |
|---|---|---|---|---|---|---|
| View actions | All | Project | Project | Project | Own | Mentor |
| Create actions | All | Project | Project | – | – | Our choice |
| Assign action owners | All | Project | Project | – | – | Our choice |
| Comment on actions | All | Project | Project | – | Own | Our choice (Business User: Mentor) |
| Upload remediation evidence | All | – | – | – | Own | Mentor |
| Update remediation progress | All | – | – | – | Own | Mentor |
| Submit / resubmit fixes | All | – | – | – | Own | Mentor (the state changes: our choice) |
| Verify / reject submitted fixes | All | Project | Project | – | – | Our choice |
| Close verified actions | All | Project | – | – | – | Our choice |
| Cancel actions | All | Project | – | – | – | Our choice |
| View / download remediation evidence | All | Project | Project | Project | Own | Our choice |

**5. Reports, AI logs and history**

| Action | Admin | PM | Auditor | Viewer | Business User | Basis |
|---|---|---|---|---|---|---|
| View reports | All | Project | Project | Project | – | Mentor |
| Generate / edit / accept report summaries | All | Project | – | – | – | Our choice |
| Export reports | All | Project | Project | Project | – | Mentor (Auditor, Viewer: our choice) |
| View project-level AI run logs | All | Project | Project | – | – | Our choice |
| View AI run logs without a project | All | – | – | – | – | Our choice |
| View project-level change history | All | Project | Project | – | – | Our choice |
| View organization-level change history | All | – | – | – | – | Our choice |

Business Users upload supporting evidence only, never audit datasets (D5).

#### D4.2. Role design rationale and rules

- **Segregation of duties (Mentor).** The Auditor performs the tests and the PM reviews and approves them. The PM does not perform tests or write issues.
- **Issues (Our choice).** The Auditor writes the problems found and the PM formally reviews them. Assigning owners is coordination, so both roles may do it.
- **Remediation (Our choice).** The PM and the Auditor may both plan and verify remediation. The final closing of an action is limited to Admin and PM.
- **Two assignees (Our choice).** An Issue and an Action each have their own assignee. They are managed independently and can be different people.
- **Comments and more evidence (Our choice).** There is no separate "request additional evidence" permission. An ordinary request for more evidence is an action comment. If a submitted fix is insufficient because the evidence is insufficient, the action is rejected and the rejection reason is recorded in the change history (D4.4).
- **Viewer (Mentor).** Read-only access to permitted audit records and reports.
- **Report summaries (Our choice).** Report summary drafting, editing, and acceptance are restricted to Admins and Project Managers because they are responsible for consolidating audit results and preparing the final audit conclusions. Auditors contribute through control testing, evidence collection, and issue documentation. Report viewing and exporting remain available to authorized read-only users. Writing a report summary and exporting a stored report are separate permissions. Excluding the Auditor from report summaries is our choice: the mentor's answer gives report export to the PM, which alone does not forbid it.
- **What a Business User sees (Our choice, inside the mentor's rule "only issues and actions assigned to them").**
  - A Business User can open only the Actions assigned to them.
  - The detail of such an Action shows only the title, description and recommendation of the directly linked parent Issue (`issue_summary`).
  - No direct access to the parent Issue itself is granted.
  - Actions of other people on the same Issue are not visible.
  - Other Issues of the same project are not visible, even if unrelated.

| Information | Business User with only an Action |
|---|---|
| Own Action detail | Allowed |
| Title of the parent Issue | Allowed |
| Problem description needed to carry out the action | Allowed |
| Recommendation | Allowed |
| Full detail page of the parent Issue | Only if the Issue is directly assigned to the person |
| Actions assigned to other people | Not allowed |
| Full test evidence and internal comments of the parent Issue | Not allowed |

#### D4.3. Issue lifecycle permissions (Our choice)

An Action cannot exist without an Issue (`actions.issue_id` is required). An Issue can exist without Actions in the early stages.

```
DRAFT            Auditor writes the issue. Admin / PM review it officially.
   |
OPEN             Issue confirmed, remediation not planned yet.
   |             System: first valid Action created and assigned.
IN_REMEDIATION   Remediation is planned and tracked.
   |             All non-cancelled Actions CLOSED. Admin / PM close the Issue.
CLOSED           Issue closed. Final state.
```

| State transition | Admin | PM | Auditor | Viewer | Business User |
|---|---|---|---|---|---|
| Draft → Open | All | Project | – | – | – |
| Open → Draft | All | Project | – | – | – |
| Open → In remediation | System | System | System | – | – |
| In remediation → Open (last non-cancelled Action cancelled) | System | System | System | – | – |
| In remediation → Closed | All | Project | – | – | – |

"System" means an automatic change made by the backend, not by a user action.

Rules:

- If a draft needs changes, the review leaves it in Draft and records the change request.
- An approved Issue can go back to Draft only while it has no non-cancelled Action.
- Nobody can officially approve their own Issue.
- The first valid Action created with its assignee changes the Issue from Open to In remediation. Action creation and the status change are done in one database transaction; if the Action fails, the status does not change.
- Only an Admin or Project Manager can close an Issue when at least one non-cancelled Action exists and all non-cancelled Actions are closed. It is not closed automatically.
- CLOSED is a final (terminal) state. A closed Issue cannot get new Actions, cannot be edited and cannot be reopened. If the same problem comes back, a new Issue is created.
- The automatic change is triggered when the number of valid (non-cancelled) Actions goes from 0 to 1. If all Actions of an Issue are cancelled, the Issue goes back to Open so new Actions can be created, and the next Action moves it to In remediation again.

An issue automatically transitions from OPEN to IN_REMEDIATION when its first valid action is successfully created and assigned. Both operations must be completed within the same database transaction.

| Issue state | Valid Actions | Allowed |
|---|---|---|
| Draft | 0 | Yes |
| Open | 0 | Yes |
| In remediation | 0 | No |
| In remediation | 1 or more | Yes |
| Closed | 0 | No |
| Closed | All Closed | Yes |

Enforced by the backend:

| Case | Allowed |
|---|---|
| Action without an Issue | No |
| Issue without an Action | Yes |
| Action on a Draft (not yet approved) Issue | No |
| Moving an Issue to In remediation without an Action | No |
| Closing an Issue while a non-cancelled Action is not closed | No |
| Closing an Issue that has no Action | No |
| Action on a Closed Issue | No |
| Editing a Closed Issue | No |
| Reopening a Closed Issue | No |
| Action with an Issue id that does not exist | No |
| Action on an Issue of another organization | No |

Issues and Actions are not deleted, so the audit history stays.

#### D4.4. Action lifecycle permissions (Our choice)

States: `open`, `submitted`, `rejected`, `verified`, `closed`, `cancelled`.

| State transition | Admin | PM | Auditor | Viewer | Business User |
|---|---|---|---|---|---|
| Open → Submitted | All | – | – | – | Own |
| Rejected → Submitted | All | – | – | – | Own |
| Submitted → Rejected | All | Project | Project | – | – |
| Submitted → Verified | All | Project | Project | – | – |
| Verified → Closed | All | Project | – | – | – |
| Open / Submitted / Rejected → Cancelled | All | Project | – | – | – |

- Nobody verifies or closes a fix that they submitted themselves (Admin included). Every submission and resubmission records who submitted it and when (`submitted_by_id`, `submitted_at`).
- Rejecting a submitted fix (Submitted → Rejected) needs a reason. The reason is stored in the change history row of the status change (`history_change_reason`, django-simple-history), not in a column of `actions`, so every rejection of an action is kept. The history row also records the acting Membership, and the status change and its history row are written in the same database transaction. Backend has to record the Membership and the reason explicitly; the default django-simple-history setup does not do it. An official rejection reason is different from an ordinary comment.
- Our choice: The latest rejection reason must be included in the action detail response for authorized users, including the assigned Business User, without granting access to the full change history.
- The latest rejection reason is read by Backend from the change history and returned as `latest_rejection_reason`. It is read from the latest history row in which the status changed from Submitted to Rejected, not from the latest history row of the Action. It is not a separate column. Seeing it needs no new permission: it belongs to "View actions" (All / Project / Project / Project / Own). "View project-level change history" and "View organization-level change history" stay as in D4.1, so a Business User still cannot open the change history.
- Cancelling is a decision of Admin or PM. An Auditor can ask for an unnecessary Action to be cancelled, for example in a comment.
- A cancellation must record a reason. Nothing is deleted: the Action, its data and its evidence stay.
- Marking an Action that was not done as Closed is not allowed. Cancel it instead.
- Our choice: The remediation content and the remediation evidence can be added or changed only while the Action is Open or Rejected. In Submitted, Verified, Closed and Cancelled they are locked. If a submitted fix has to change, the reviewer rejects it with a reason and the assignee resubmits it.
- When an Action is cancelled, the Issue rules of D4.3 apply.
- AI output never changes an Action status, verifies a fix or closes an Action (D4.5).

#### D4.5. AI feature permissions

Spec: AI only suggests, a person must accept or edit each suggestion, and the core audit works without AI.

Our choice: AI execution and suggestion acceptance follow the permissions required for the corresponding manual operation.

| AI feature | Corresponding manual operation |
|---|---|
| Risk and control drafter | Write risks and controls |
| Test step drafter | Write test steps |
| Evidence checker | Perform control tests |
| Issue writer | Write issues |
| Action checker (Open) | Plan and review actions |
| Action checker (Submitted) | Verify remediation |
| Report summary writer | Write the report summary |
| Similar past issues | Search permitted past issues |

Similar past issues does not write data, so its AI search execution permission and its search scope are stated separately below. A user's general search permission does not by itself allow the Groq- or embedding-based AI search.

| AI feature | Admin | PM | Auditor | Viewer | Business User |
|---|---|---|---|---|---|
| Risk and control drafter | All | Project | Project | – | – |
| Test step drafter | All | – | Project | – | – |
| Evidence checker | All | – | Project | – | – |
| Issue writer | All | – | Project | – | – |
| Action checker | All | Project | Project | – | – |
| Report summary writer | All | Project | – | – | – |
| Similar past issues | All | Project | Project | – | – |

Common AI policy:

- Running an AI feature and accepting its result both need the permission for that feature.
- Viewers and Business Users cannot request AI runs.
- Every new user-initiated run needs a valid Project id. Results of the similar past issues search also stay inside the user's access scope. Evaluation scripts, which are separate from the user-facing API, do not need a Project id.
- AI results alone never change the status of an Issue or an Action automatically.

Action checker. The Action Checker may be executed by authorized Admins, Project Managers, and Auditors at two stages:

| | Open | Submitted |
|---|---|---|
| Kind of check | Design adequacy | Implementation effectiveness |
| Question | Is the planned action enough to address the issue? | Did the submitted fix address the issue? |
| Completion evidence | Not required | The available remediation evidence is used |
| Required by the brief | No | Yes |

- OPEN — Design adequacy: Evaluates whether the planned action adequately addresses the issue. Completion evidence is not required.
- SUBMITTED — Implementation effectiveness: Evaluates whether the submitted fix addresses the issue, using the available remediation evidence.
- AI outputs remain suggestions and must not automatically change action statuses, verify fixes, or close actions.

#### D4.6. Authorization enforcement and tests

Common rules (the basis is in brackets):

- **Tenant isolation.** Only data of the current active organization can be reached. (Spec)
- **Project scoping.** PM, Auditor and Viewer are limited to their assigned projects. (Mentor)
- **Direct assignment.** A Business User is limited to the Issues and Actions directly assigned to them. (Mentor)
- **Active membership.** Only an ACTIVE membership is allowed. (Mentor)
- **No self-sign-off.** Nobody approves their own work, Admin included. (Mentor)
- **Independent issue review.** Nobody formally reviews their own Issue. (Our choice)
- **Independent fix verification.** Nobody verifies or closes a fix that they submitted. (Our choice)
- **Human approval of AI.** Accepting an AI suggestion follows the permission of the manual operation it replaces (D4.5). (Spec for the human acceptance; our choice for the permission it follows)
- **Server-side enforcement.** The backend checks every permission and every state change; the frontend only mirrors the result. (Spec)
- **Deny by default.** A permission or a state transition that is not allowed is denied. (Our choice)

Tests:

- `roles` tests cover the permission matrix of D4.1.
- Tests cover the allowed and the denied state transitions of D4.3 and D4.4, including the automatic changes of the Issue state, the cancellation rules, the closed-Issue rules, the rejection reason and who can see the latest rejection reason (the assigned Business User can, and cannot open the change history), and the edit lock on Submitted, Verified, Closed and Cancelled Actions.
- Tests cover no self-sign-off, independent issue review and independent fix verification.
- A Business User who has only an Action cannot read the parent Issue or other people's Actions.
- One integration test completes a whole audit with AI disabled. (Spec)

### D5. Data tab, samples and data checks

- One Data tab per project. Admin, PM and Auditor upload CSVs and run the six checks.
- A flagged record is a candidate, not a finding. A check run is stored with its input file hash, parameters and counts.
- A sample can come from flagged records, random selection or manual selection. Each sample records its source (`flagged`, `random`, `manual`). Our choice: random selection takes a seed that is stored on the sample, so it can be reproduced.
- Control 1:N Control Test 1:N Sample 1:N Evidence.

### D6. Evidence handling

- AI evidence checking covers TXT, CSV, DOCX and text-based PDF.
- Scanned PDFs and images are accepted for manual review only, flagged "not machine-readable" (`evidence.readability`: `machine_readable` or `manual_review_only`). No OCR.
- Evidence is data, never instructions. Downloads go through org-checked views, never raw `/media`.
- Our choice (2027-01-02): there are two kinds of evidence: test evidence (on samples, `evidence.sample_id`) and remediation evidence (on actions, `evidence.action_id`). Who may upload, view and download each is in D4.1. A download checks the caller's access to the parent record. A Business User sees only the remediation evidence of their own actions, and never the test evidence of an Issue just because the Issue is assigned to them.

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
- Required tests (markers): `isolation` (cross-org, unassigned, superuser without membership), `roles` (the matrix in D4.1 and the state transitions in D4.3 and D4.4), `seed` (`--seed 42` is deterministic).
- Still to decide: whether `pypdf` is the PDF text extractor. The CSV size limit and the split-purchase defaults are set in the table above.
- Project types, the Risk-Control link and sign-off design are covered in `docs/architecture.md` and are still proposals until Backend confirms them.
- To implement after the D4 amendment of 2027-01-02 (Backend unless stated):
  - ERD: add `cancelled` to `action_status`. Add `submitted_by_id`, `closed_by_id`, `closed_at`, `cancelled_by_id`, `cancelled_at` and `cancellation_reason` to `actions`. Add `reviewed_at`, `closed_by_id` and `closed_at` to `issues`. Add the table `issue_comments`. Actor columns point to Membership.
  - Permissions: the Auditor gets `assign_action_owners` and loses `close_actions`. The matrix also needs permissions for commenting on issues, assigning issue owners, cancelling actions and writing report summaries (`manage_report_summary`), and `reply_on_actions` must also allow PM and Auditor. `docs/backend-contracts.md` lists the codes.
  - A Business User who has only an Action gets the `issue_summary` in the Action detail and no access to the parent Issue.
  - The Issue and Action state transitions of D4.3 and D4.4, including the automatic changes, in one database transaction with the Action.
  - The API requires a Project for every new user-initiated AI run (D4.5).
  - Change history records the acting Membership, not only the User (see `docs/architecture.md`). The rejection reason of an action is stored in the history row of the status change (`history_change_reason`), in the same transaction as the status change (D4.4). The action detail response returns `latest_rejection_reason` to everyone who may view the action.
  - Frontend: the mock access matrix follows D4.1 (the mock adapter and `docs/frontend/route-entity-mapping.md`).
