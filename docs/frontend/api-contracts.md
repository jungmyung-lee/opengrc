# Frontend/backend contract register

The architecture and ADR documents are the authority for business rules. They do not prove an HTTP endpoint exists. As of this implementation, `apps/audits/urls.py` and `apps/data_checks/urls.py` have empty `urlpatterns`; there are no Django serializers or feature views. No endpoints below are confirmed or called by the prototype.

## Confirmed backend-facing decisions

- Active organization comes from the Django session and is rechecked on every request. The organization ID is not trusted from a URL or request body.
- Active membership and server-side `can(request, action)` govern access. Cross-organization and unassigned records return generic 404s.
- Roles are `admin`, `project_manager`, `auditor`, `viewer`, and `business_user`; active membership is required. Business users only see their assigned issues/actions (inside an assigned action they see a limited `issue_summary` of the parent issue) and may submit authorized action evidence/comments.
- Project statuses are `planning`, `fieldwork`, `reporting`, `closed`; control-test statuses are `draft`, `in_progress`, `submitted`, `signed_off`, `returned`; issue statuses are `draft`, `open`, `in_remediation`, `closed`; action statuses are `open`, `submitted`, `verified`, `closed`, `rejected`, `cancelled`. Who may make each transition: ADR 0001 D4.3 and D4.4. The action detail response includes `latest_rejection_reason` for every user who may view the action, including the assigned Business User (ADR 0001 D4.4). It is read from the change history, not stored as a column.
- AI is suggestion-only with human acceptance; CSV flagged records are candidates, not findings. Evidence downloads are authorized Django views, never raw media URLs.
- The documented data-check inputs and required columns are in `docs/decisions/0001-tenancy-roles-data-contracts.md`.

## Proposed operations needing confirmation

All request/response bodies, URLs, authentication details, permissions, and error codes in this table are **TBD**. The suggested route names are not endpoint claims.

| Feature | Proposed operation | Method / endpoint | Request and response | Permission / errors |
|---|---|---|---|---|
| Session and organization | Login, current membership, switch active organization, logout | TBD | Django session/CSRF behavior and membership DTO TBD | Active membership; 401/403 TBD |
| Dashboard | Accessible portfolio summary, assigned work, recent activity | GET TBD | Summary DTO, tenant/project scope TBD | Role-filtered; 404 isolation; errors TBD |
| Project types | List/read/create/update configuration | TBD | Labels, rank scales, rounds, custom field schema TBD | Admin; 403/409/validation TBD |
| Projects | List/detail/create/update/assignments | TBD | Exact fields, filters, paging and transitions TBD | Admin/PM per ADR; 404 isolation; errors TBD |
| Objectives, risks, controls, RCM | CRUD and risk-control linking | TBD | Exact DTOs, relationship operations TBD | ADR role matrix; same-project linking; errors TBD |
| Control tests | Create/update/submit, samples, steps, sign-off decision/history | TBD | Step schema, sample/evidence references TBD | Auditor work, PM review; no self-signoff; errors TBD |
| Evidence | Upload metadata, authorized preview/download | TBD | Multipart limits, hash, readability, response body TBD | Project/action scoped; 404 isolation; errors TBD |
| Issues/actions | Create, view, update, assign, comment, remediation evidence, submit / verify / reject / close / cancel (D4.1 has no delete permission) | TBD | Exact fields and state transitions TBD | Role and assigned-action constraints; errors TBD |
| Data checks | CSV upload/template, run checks, list/detail flagged records | TBD | Six checks known; multipart, parameters, run DTO TBD | Admin/PM/Auditor; flagged rows candidate-only; errors TBD |
| AI | Create run, poll/read run, list suggestions, accept/reject/retry | TBD | Seven feature payload schemas and run/suggestion DTO TBD | Feature permission; acceptance follows target action; errors TBD |
| Reports/history | Generate/list/download report; read scoped audit history | TBD | DOCX/XLSX response and history DTO TBD | Authorized project members; errors TBD |
| Global search | Search permitted records | TBD | Search fields, ranking, pagination TBD | Search results must obey current tenant and project scope |

Before wiring a feature, confirm for each operation: exact Django URL name and path, method, request and response schema, session/CSRF behavior, permission action, query/pagination shape, state conflicts, file handling, and 401/403/404/409/429/500 behavior. Until then, do not invent client models or send requests.
