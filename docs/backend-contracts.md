
# Backend Contracts

This document defines the shared interfaces for organization context,
authorization and tenant isolation in OpenGRC.

All application teams should use these interfaces instead of implementing
their own membership and organization checks.

## 1. Request Organization Context

TenantContextMiddleware runs after Django AuthenticationMiddleware.

For authenticated users, it resolves the active organization from their
ACTIVE memberships and attaches:

- `request.organization`: Current Organization instance.
- `request.membership`: Current verified Membership instance.

Behavior:

- One active membership: automatically selected.
- Multiple active memberships: explicit organization selection required.
- No active memberships: no organization context.
- Inactive or LEAVER membership: cannot provide organization access.
- Superuser without membership: no organization access.

The session key is `active_organization_id`.

Never trust an organization ID supplied by a URL, form or request body
as proof of authorization.

## 2. Protecting Organization Views

Use the shared decorator for organization-protected views:

```python
from apps.accounts.decorators import organization_required


@organization_required
def project_list(request):
    organization = request.organization
    membership = request.membership
```

The decorator verifies authentication, user activity and membership
ownership against the database.

Do not apply this decorator to login, logout, post-login or organization
selection endpoints.

## 3. Centralized Permissions

Use:

```python
from apps.accounts.permissions import can

if not can(request, "create_projects"):
    raise PermissionDenied
```

Supported action names:

- manage_memberships
- manage_project_types
- view_projects
- create_projects
- assign_project_team
- plan_objectives
- manage_risks_controls
- upload_csv
- run_data_checks
- perform_tests
- upload_test_evidence
- write_issues
- review_issues
- approve_signoffs
- create_actions
- assign_action_owners
- verify_actions
- close_actions
- export_reports
- manage_report_summary
- view_issues_actions
- reply_on_actions
- upload_action_evidence
- update_assigned_actions
- view_ai_run_log

Authorization is deny-by-default.

Changes required by ADR 0001 D4 (amended 2027-01-02):

- Auditor: add `assign_action_owners`, remove `close_actions`.
- `reply_on_actions` (comments on actions) is also allowed for Project Manager and Auditor.
- `manage_report_summary`: write, edit and accept report summaries (Admin, Project Manager). `export_reports` stays for viewing and exporting reports.
- New permissions are needed for commenting on issues, assigning issue owners and cancelling actions. Backend chooses their names; the allowed roles are in ADR 0001 D4.1.
- A Business User reaches their Issues and Actions by direct assignment, not through a project. Do not use `get_project()` for them: it requires `view_projects`, which the Business User does not have, and that permission should not be widened. Use a separate access path that checks the direct assignment and the organization (ADR 0001 D3).
- The action detail response includes `latest_rejection_reason`, read from the change history for every user who may view the action, including the assigned Business User. It needs no new permission and does not open the change history to the Business User (ADR 0001 D4.4).

Business Users must provide the relevant resource:

```python
can(request, "update_assigned_actions", action)
```

The resource must have an `assignee_id` matching the current membership ID.

Unknown actions are denied.

## 4. Organization-Scoped Querysets

For models with direct organization ownership:

```python
from apps.accounts.scoping import organization_scoped_queryset

projects = organization_scoped_queryset(
    request,
    Project.objects.all(),
)
```

For models owned through a project:

```python
records = organization_scoped_queryset(
    request,
    Control.objects.all(),
    organization_lookup="project__organization",
)
```

The helper validates the current membership against the database and
returns an empty queryset when tenant context is invalid.

## 5. Safe Object Retrieval

Use the shared 404 helper:

```python
from apps.accounts.scoping import (
    get_organization_scoped_object_or_404,
)

project = get_organization_scoped_object_or_404(
    request,
    Project.objects.all(),
    pk=project_id,
)
```

Records outside the current organization must return 404.

Do not retrieve an object globally and check its organization afterward.

## 6. Error Handling

- 302: Authentication or organization-selection redirect.
- 403: Authenticated user lacks required access.
- 404: Record does not exist within the authorized organization.
- ValidationError: Invalid business operation or input.

## 7. Current Implementation Boundaries

The following capabilities still require additional implementation:

- ProjectAssignment-based visibility restrictions.
- Project-level authorization for Admin, Project Manager, Auditor and Viewer.
- Prevention of self-approval, including Admins (test sign-offs, issue review, fix verification and closing: ADR 0001 D4.6).
- Integration of these contracts into future Audit and Data Checks views.

Until these are implemented, teams must not assume that organization scoping
alone provides project-level authorization.

## 8. Testing

Run the full test suite:

```bash
docker compose exec web python manage.py test
```

Validate Django configuration:

```bash
docker compose exec web python manage.py check
```

Validate migration consistency:

```bash
docker compose exec web python manage.py makemigrations --check --dry-run
```

Run account linting:

```bash
docker compose exec web ruff check apps/accounts
docker compose exec web ruff format --check apps/accounts
```

## 9. AI Task and Actor Contracts

AI actor foreign keys always reference `accounts.Membership`, never
`accounts.User`:

- `AIRun.organization` -> `Organization`
- `AIRun.requested_by` -> `Membership`
- `AISuggestion.edited_by` -> nullable `Membership`
- `AISuggestion.decided_by` -> nullable `Membership`

Services accept `requested_by_id` and validate that it is a Membership in the
same organization as the run. The django-q2 task contract is explicit:
`ai.tasks.enqueue_ai_feature` and `ai.tasks.run_ai_feature` accept
`requested_by_membership_id` (not a User id). Invalid User ids or Memberships
from another organization are rejected before an `AIRun` is created or queued.

Migration `ai.0003_ai_foreign_keys` reconciles legacy integer columns before
adding the foreign keys. Legacy `AIRun.requested_by_id` values that match a
User are mapped to that user's Membership in the run organization; otherwise a
Membership id is accepted only when it belongs to the run organization or can
supply a missing organization. Missing organizations are inferred when the
requester has exactly one Membership. Unresolvable runs are deleted together
with their suggestions. Suggestion actors are Membership-first in the run
organization, then User-id fallback, then `NULL` when unresolved.
