
# OpenGRC API Contract

## 1. Overview

The OpenGRC backend exposes a REST API using Django REST Framework.

- Authentication: Django session authentication.
- Authorization: Organization membership and role-based permissions.
- Content type: application/json.
- Date format: YYYY-MM-DD.
- Timestamps: ISO 8601.
- Resource serializers reject unknown request fields. Other endpoints may ignore additional fields.

All endpoint paths below are relative to the API root `/api/`.

For example, `GET /health/` is accessed at `/api/health/`.

## 2. Health Check

### Check API health

GET /health/

Authentication: Not required.

Success: 200

```json
{
  "status": "ok"
}
```

## 3. Authentication

Authentication uses Django session cookies.

### Initialize CSRF

GET /csrf/

Response:

```json
{
  "detail": "CSRF cookie set."
}
```

The response sets the CSRF cookie.

### Login

POST /login/

Request:

```json
{
  "username": "harshal",
  "password": "your-password"
}
```

Requires the CSRF header.

Success: 200

```json
{
  "detail": "Login successful."
}
```

Invalid credentials: 401

Malformed request: 400

The response establishes an authenticated Django session.

### Logout

POST /logout/

Requires a POST request and a valid CSRF token.

Authentication is not required by the current implementation.
Calling logout clears the current session and returns success.

## 4. Current user

GET /me/

Requires authentication.

Response:

```json
{
  "user": {
    "id": 1,
    "username": "harshal",
    "email": "harshal@example.com"
  },
  "memberships": [
    {
      "id": 10,
      "organization": {
        "id": 5,
        "name": "Example Organization"
      },
      "role": "admin"
    }
  ],
  "active_organization": {
    "id": 5,
    "name": "Example Organization",
    "membership_id": 10,
    "role": "admin"
  }
}
```

`active_organization` can be null when no active organization context is established.

Only active memberships are returned.

## 5. Organization switching

POST /organizations/switch/

Requires authentication and CSRF.

Request:

```json
{
  "organization_id": 5
}
```

A positive integer or a string containing a positive integer is accepted.

Success: 200

```json
{
  "detail": "Organization switched.",
  "active_organization": {
    "id": 5,
    "name": "Example Organization",
    "membership_id": 10,
    "role": "admin"
  }
}
```

Returns 404 if the authenticated user does not have an active membership in the requested organization.

The frontend should fetch GET /me/ after switching to refresh its organization context.

## 6. Project types

### List project types

GET /project-types/

Requires `view_project_types`.

Returns an array of project types belonging to the active organization.

### Create project type

POST /project-types/

Requires `manage_project_types`.

Request:

```json
{
  "name": "Financial Audit",
  "labels": {},
  "rating_scales": {},
  "testing_rounds": [],
  "custom_field_defs": []
}
```

The JSON configuration values are application-defined.

Success: 201

### Retrieve project type

GET /project-types/{project_type_id}/

Requires `view_project_types`.

### Update project type

PATCH /project-types/{project_type_id}/

Requires `manage_project_types`.

Only supplied fields are updated.

Allowed fields:

- name
- labels
- rating_scales
- testing_rounds
- custom_field_defs

Unknown fields are rejected.

## 7. Projects

### List projects

GET /projects/

Requires `view_projects`.

Admins can see all projects in their active organization.

Other authorized roles can see projects to which they have an active assignment.

### Create project

POST /projects/

Requires `create_projects`.

Request:

```json
{
  "name": "Financial Audit 2026",
  "project_type": 1,
  "status": "planning",
  "period_start": "2026-01-01",
  "period_end": "2026-12-31",
  "custom_fields": {}
}
```

Allowed statuses:

- planning
- fieldwork
- reporting
- closed

`status`, `period_start`, `period_end`, and `custom_fields` are optional.

Success: 201

The response includes:

- id
- name
- project_type
- project_type_name
- status
- period_start
- period_end
- custom_fields
- created_by_membership_id
- created_at

A project created by a Project Manager automatically receives an assignment for that manager.

### Retrieve project

GET /projects/{project_id}/

Requires `view_projects` and project visibility.

### Update project

PATCH /projects/{project_id}/

Requires `manage_projects`.

Project Managers must have an active assignment to the project.

Allowed fields:

- name
- project_type
- status
- period_start
- period_end
- custom_fields

## 8. Project assignments

### List assignment history

GET /projects/{project_id}/assignments/

Requires access to the project.

Returns assignment records, including revoked assignments.

Response fields:

- id
- membership_id
- member_username
- member_role
- assigned_by_membership_id
- assigned_by_username
- created_at
- revoked_at
- revoked_by_membership_id
- revoked_by_username
- revocation_reason

### Assign a member

POST /projects/{project_id}/assignments/

Requires `assign_project_team`.

Request:

```json
{
  "membership_id": 12
}
```

The member must belong to the active organization.

Success: 201

### Revoke an assignment

POST /projects/{project_id}/assignments/{assignment_id}/revoke/

Requires `assign_project_team`.

Request:

```json
{
  "reason": "Member moved to another project"
}
```

The reason is optional.

Revocation preserves assignment history rather than deleting the record.

## 9. Role permissions

| Role | View projects | Create projects | Manage projects | View project types | Manage project types | Assign project team |
|---|---|---|---|---|---|---|
| Admin | Yes | Yes | Yes | Yes | Yes | Yes |
| Project Manager | Yes | Yes | Yes | Yes | No | Yes |
| Auditor | Yes | No | No | Yes | No | No |
| Viewer | Yes | No | No | Yes | No | No |
| Business User | No | No | No | No | No | No |

Project-level visibility still applies. Non-admin roles only see projects with active assignments.

## 10. Error handling

The API uses standard HTTP status codes.

| Status | Meaning |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 400 | Invalid request or validation failure |
| 401 | Authentication required or invalid credentials |
| 403 | Authenticated user lacks permission or CSRF validation failed |
| 404 | Resource not found or hidden by organization/project isolation |

Validation errors are returned as JSON.

The frontend should not assume that every error has exactly the same response structure. It should handle both `detail` and field-level validation errors.

## 11. Frontend integration notes

- Use `credentials: "include"` for fetch requests.
- Initialize the CSRF cookie before login.
- Read the CSRF token from the CSRF cookie and send it in the `X-CSRFToken` header.
- Preserve the authenticated session cookie.
- Fetch `/me/` after login and after organization switching.
- Do not assume a project is accessible merely because its ID is known.
- Treat 401 as an authentication failure.
- Treat 403 as a permission or CSRF failure.
- Treat 404 as a resource that is unavailable in the current context.
- CSRF protection applies to login and logout, as well as authenticated session-based DRF requests that modify data.
- CSRF failures from Django-protected login/logout views may return HTML rather than JSON.
- Logout is currently allowed without an authenticated session.