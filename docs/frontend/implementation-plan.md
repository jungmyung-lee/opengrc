# Frontend implementation plan

## Repository findings

- [ADR 0002](../decisions/0002-nextjs-frontend-and-api.md) D1 confirms the mentor's decision to use Next.js with shadcn/ui in `frontend/` for the production application. D2–D8 remain proposals.
- Django already handles login, organization selection, membership checks and project assignments. The Next.js demo uses synthetic data in browser storage while the team defines the API.
- [ADR 0001](../decisions/0001-tenancy-roles-data-contracts.md) defines tenancy, roles, project scope, data-check schemas and audit workflow rules.

## Plan and delivery state

1. **Workspace — demo delivered.** The standalone Next.js app includes a responsive dashboard, organization and account switching, project search, and screens for issues, actions and AI review.
2. **API/auth/tenant context — pending.** Agree on how Next.js signs users in, retrieves their memberships and switches the active organization through the Django API.
3. **Projects, project types, objectives, risks, controls, matrix — pending.** Connect the Next.js screens to Django once the team confirms the API contracts.
4. **Testing, samples, evidence, sign-offs — pending.** Need confirmed test-step schemas and authorized upload/download operations.
5. **Issues and remediation — pending.** Need backend actions, lifecycle transitions, comments, reminders, and reviewer contracts.
6. **CSV data checks — pending.** Rule contracts are documented in ADR 0001, but upload/run/result HTTP operations are absent.
7. **AI suggestions and run log — pending.** The [AI feature guides](../ai/) describe the workflows. The team still needs to agree on API contracts for starting runs, polling status and reviewing suggestions.
8. **Reports, history, organization admin, global search — pending.** Need authorized API endpoints and export contracts.
9. **Accessibility, responsive checks, tests, performance — in progress.** The demo includes keyboard focus styles, a skip link and reduced-motion support. Tests cover navigation, organization switching and synthetic data. Full workflow tests depend on API integration.

## Design choices

- Build application screens in Next.js. Replace the demo's local store with a client for the Django API as endpoints become available.
- Keep the demo data visibly marked as synthetic and disconnected. Do not treat its numbers as audit results.
- The demo account switcher previews roles. Once the proposed `GET /api/me/` endpoint provides allowed actions, use them to control which actions the UI shows. Django enforces access on every request.
- Keep standard audit workflows usable without AI. Treat AI output as unapproved text until Django confirms an accepted decision.
- Follow the role matrix and project scope in ADR 0001 and the lifecycle values in [the architecture guide](../architecture.md).

## Unresolved dependencies

1. Remaining Django models and migrations for audit workflows, reports and data checks.
2. API contracts for login, active-organization selection, session expiry, CSRF and allowed actions.
3. HTTP methods, paths and payload schemas for each operation in [the contract register](api-contracts.md).
4. Confirmed project type JSON schema, test-step JSON schema, and custom-field validation rules.
5. Upload limits, file allowlist, upload status response, authorized download response, and evidence metadata contract.
6. Test sign-off, issue, remediation, AI acceptance, report generation, and history operations and their error responses.
