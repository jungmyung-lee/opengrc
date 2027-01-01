# OpenGRC API Contract

## 1. Overview

The OpenGRC backend exposes a REST API using Django REST Framework.

- Authentication: Django session authentication.
- Authorization: Organization membership and role-based permissions.
- Content type: `application/json`.
- Date format: `YYYY-MM-DD`.
- Timestamps: ISO 8601.
- Resource serializers reject unknown request fields. Other endpoints may ignore additional fields.

All endpoint paths below are relative to the API root `/api/`.

For example, `GET /health/` is accessed at `/api/health/`.

## 2. Health Check

### Check API health

`GET /health/`

**Authentication:** Not required.

**Success:** `200 OK`

```json
{
  "status": "ok"
}
```

## 3. Authentication

Authentication uses Django session cookies.

### Initialize CSRF

`GET /csrf/`

**Response:**

```json
{
  "detail": "CSRF cookie set."
}
```

The response sets the CSRF cookie.

### Login

`POST /login/`

**Request:**

```json
{
  "username": "harshal",
  "password": "your-password"
}
```

Requires the CSRF header.

**Success:** `200 OK`

```json
{
  "detail": "Login successful."
}
```

- Invalid credentials: `401 Unauthorized`
- Malformed request: `400 Bad Request`

The response establishes an authenticated Django session.

### Logout

`POST /logout/`

Requires a POST request and a valid CSRF token.

Authentication is not required by the current implementation.

Calling logout clears the current session and returns success.

## 4. Current User

### Retrieve current user

`GET /me/`

Requires authentication.

**Response:**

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

`active_organization` can be `null` when no active organization context is established.

Only active memberships are returned.

## 5. Organization Switching

### Switch active organization

`POST /organizations/switch/`

Requires authentication and CSRF.

**Request:**

```json
{
  "organization_id": 5
}
```

A positive integer or a string containing a positive integer is accepted.

**Success:** `200 OK`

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

Returns `404 Not Found` if the authenticated user does not have an active membership in the requested organization.

The frontend should fetch `GET /me/` after switching to refresh its organization context.

## 6. Project Types

### List project types

`GET /project-types/`

Requires `view_project_types`.

Returns an array of project types belonging to the active organization.

### Create project type

`POST /project-types/`

Requires `manage_project_types`.

**Request:**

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

**Success:** `201 Created`

### Retrieve project type

`GET /project-types/{project_type_id}/`

Requires `view_project_types`.

### Update project type

`PATCH /project-types/{project_type_id}/`

Requires `manage_project_types`.

Only supplied fields are updated.

**Allowed fields:**

- `name`
- `labels`
- `rating_scales`
- `testing_rounds`
- `custom_field_defs`

Unknown fields are rejected.

## 7. Projects

### List projects

`GET /projects/`

Requires `view_projects`.

- Admins can see all projects in their active organization.
- Other authorized roles can see projects to which they have an active assignment.

### Create project

`POST /projects/`

Requires `create_projects`.

**Request:**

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

**Allowed statuses:**

- `planning`
- `fieldwork`
- `reporting`
- `closed`

The following fields are optional:

- `status`
- `period_start`
- `period_end`
- `custom_fields`

**Success:** `201 Created`

The response includes:

- `id`
- `name`
- `project_type`
- `project_type_name`
- `status`
- `period_start`
- `period_end`
- `custom_fields`
- `created_by_membership_id`
- `created_at`

A project created by a Project Manager automatically receives an assignment for that manager.

### Retrieve project

`GET /projects/{project_id}/`

Requires `view_projects` and project visibility.

### Update project

`PATCH /projects/{project_id}/`

Requires `manage_projects`.

Project Managers must have an active assignment to the project.

**Allowed fields:**

- `name`
- `project_type`
- `status`
- `period_start`
- `period_end`
- `custom_fields`

## 8. Project Assignments

### List assignment history

`GET /projects/{project_id}/assignments/`

Requires access to the project.

Returns assignment records, including revoked assignments.

**Response fields:**

- `id`
- `membership_id`
- `member_username`
- `member_role`
- `assigned_by_membership_id`
- `assigned_by_username`
- `created_at`
- `revoked_at`
- `revoked_by_membership_id`
- `revoked_by_username`
- `revocation_reason`

### Assign a member

`POST /projects/{project_id}/assignments/`

Requires `assign_project_team`.

**Request:**

```json
{
  "membership_id": 12
}
```

The member must belong to the active organization.

**Success:** `201 Created`

### Revoke an assignment

`POST /projects/{project_id}/assignments/{assignment_id}/revoke/`

Requires `assign_project_team`.

**Request:**

```json
{
  "reason": "Member moved to another project"
}
```

The reason is optional.

Revocation preserves assignment history rather than deleting the record.

## 9. Role Permissions

| Role | View projects | Create projects | Manage projects | View project types | Manage project types | Assign project team |
|---|---|---|---|---|---|---|
| Admin | Yes | Yes | Yes | Yes | Yes | Yes |
| Project Manager | Yes | Yes | Yes | Yes | No | Yes |
| Auditor | Yes | No | No | Yes | No | No |
| Viewer | Yes | No | No | Yes | No | No |
| Business User | No | No | No | No | No | No |

Project-level visibility still applies. Non-admin roles only see projects with active assignments.

## 10. Error Handling

The API uses standard HTTP status codes.

| Status | Meaning |
|---|---|
| `200` | Successful request |
| `201` | Resource created |
| `400` | Invalid request or validation failure |
| `401` | Authentication required or invalid credentials |
| `403` | Authenticated user lacks permission or CSRF validation failed |
| `404` | Resource not found or hidden by organization/project isolation |

Validation errors are returned as JSON.

The frontend should not assume that every error has exactly the same response structure. It should handle both `detail` and field-level validation errors.

## 11. Frontend Integration Notes

- Use `credentials: "include"` for fetch requests.
- Initialize the CSRF cookie before login.
- Read the CSRF token from the CSRF cookie and send it in the `X-CSRFToken` header.
- Preserve the authenticated session cookie.
- Fetch `/me/` after login and after organization switching.
- Do not assume a project is accessible merely because its ID is known.
- Treat `401` as an authentication failure.
- Treat `403` as a permission or CSRF failure.
- Treat `404` as a resource that is unavailable in the current context.
- CSRF protection applies to login and logout, as well as authenticated session-based DRF requests that modify data.
- CSRF failures from Django-protected login/logout views may return HTML rather than JSON.
- Logout is currently allowed without an authenticated session.

## 12. Membership Management API

All membership endpoints operate within the authenticated user's active organization.

Membership management operations are restricted to users with the **Admin** role. The backend derives the active organization from the authenticated session. Clients must not send an organization ID to select or override the organization.

All paths in this section are relative to `/api/`.

### 12.1 Membership Roles

| Role | Value |
|---|---|
| Admin | `admin` |
| Project Manager | `project_manager` |
| Auditor | `auditor` |
| Viewer | `viewer` |
| Business User | `business_user` |

### 12.2 Membership Statuses

| Status | Value |
|---|---|
| Active | `ACTIVE` |
| Inactive | `INACTIVE` |
| Leaver | `LEAVER` |

### 12.3 List Organization Members

`GET /members/`

Returns all memberships belonging to the active organization, including active, inactive, and leaver memberships.

**Authentication:** Required
**Permission:** Admin

**Success response:** `200 OK`

```json
[
  {
    "id": 1,
    "username": "john",
    "email": "john@example.com",
    "role": "auditor",
    "status": "ACTIVE",
    "created_at": "2026-12-31T10:00:00Z",
    "updated_at": "2026-12-31T10:00:00Z"
  }
]
```

### 12.4 Update Member Role

`PATCH /members/{membership_id}/role/`

Changes the role assigned to a membership.

**Authentication:** Required
**Permission:** Admin

**Request body:**

```json
{
  "role": "project_manager",
  "reason": "Responsibilities changed"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `role` | string | Yes | New membership role |
| `reason` | string | Yes | Non-empty explanation for the change |

**Success response:** `200 OK`

Returns the updated membership object using the same structure as the member-list endpoint.

A role history record is created when the role is changed.

### 12.5 Update Member Status

`PATCH /members/{membership_id}/status/`

Changes the status of a membership.

**Authentication:** Required
**Permission:** Admin

**Request body:**

```json
{
  "status": "INACTIVE",
  "reason": "Temporary access suspension"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `status` | string | Yes | New membership status |
| `reason` | string | Yes | Non-empty explanation for the change |

**Success response:** `200 OK`

Returns the updated membership object.

A status history record is created when the status is changed.

**Important:** A membership with `LEAVER` status cannot be reactivated through this endpoint. Use the dedicated rehire endpoint instead.

### 12.6 Rehire a Member

`POST /members/{membership_id}/rehire/`

Reactivates a membership with `LEAVER` status.

**Authentication:** Required
**Permission:** Admin

**Request body:**

```json
{
  "reason": "Returning to the organization"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | Yes | Non-empty explanation for reactivation |

**Success response:** `200 OK`

Returns the updated membership object with status `ACTIVE`.

A status history record is created for the rehire operation.

### 12.7 Retrieve Membership History

`GET /members/{membership_id}/history/`

Returns the combined role and status history for a membership, ordered from newest to oldest.

**Authentication:** Required
**Permission:** Admin

**Success response:** `200 OK`

```json
[
  {
    "old_role": "auditor",
    "new_role": "project_manager",
    "changed_by_username": "admin",
    "reason": "Role change",
    "created_at": "2026-12-31T10:05:00Z",
    "type": "role"
  },
  {
    "old_status": "ACTIVE",
    "new_status": "INACTIVE",
    "changed_by_username": "admin",
    "reason": "Status change",
    "created_at": "2026-12-31T10:03:00Z",
    "type": "status"
  }
]
```

The `type` field identifies whether an entry represents a role or status change.

**History entry fields:**

| Field | Role event | Status event |
|---|---|---|
| `old_role` | Yes | No |
| `new_role` | Yes | No |
| `old_status` | No | Yes |
| `new_status` | No | Yes |
| `changed_by_username` | Yes | Yes |
| `reason` | Yes | Yes |
| `created_at` | Yes | Yes |
| `type` | `role` | `status` |

Rehire operations are recorded as status history events.

### 12.8 Membership API Error Responses

| HTTP status | Meaning |
|---|---|
| `400 Bad Request` | Invalid role/status, missing or blank reason, unknown request fields, or invalid state transition |
| `401 Unauthorized` | Authentication is required |
| `403 Forbidden` | Authenticated user does not have Admin permissions |
| `404 Not Found` | Membership does not exist in the active organization |

Membership IDs belonging to another organization are treated as nonexistent resources. This prevents cross-organization information disclosure.

### 12.9 Security and Validation Rules

- The active organization is determined by the authenticated session.
- Membership operations are restricted to Admin users.
- Clients cannot override organization ownership through request fields.
- Unknown request fields are rejected.
- Reasons are mandatory for role changes, status changes, and rehire operations.
- Business rules, including valid transitions and protection against removing the last active Admin, are enforced by the account service layer.
- Membership role and status changes are recorded in their respective history models.
- All membership queries are scoped to the active organization.