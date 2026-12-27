# Frontend implementation plan

## Repository findings

- The approved repository architecture is Django templates + HTMX + Bootstrap 5, with no JavaScript build. `templates/` and `static/` are empty placeholders.
- `config/urls.py` currently registers only Django admin and the project/data URL includes. Both app URL lists are empty.
- The only application model currently present is the global Django `User`; no organization, membership, project, audit, or API models/serializers/permissions exist yet.
- ADR 0001 confirms tenancy, five membership roles, project assignment scoping, exact data-check schemas, and several audit workflow rules. It does not define HTTP endpoints.
- The current branch is `dev/frontend`; it was kept as-is. The working tree was clean before implementation.

## Plan and delivery state

1. **Analysis and shell — prototype delivered.** Added a standalone dashboard shell with navy navigation, organization context, role profile, responsive layout, search dialog, light/dark preview, KPI summary, project table, my-work queue, and activity feed.
2. **API/auth/tenant context — blocked on backend contracts.** No API or login/session contract exists. Demo operations say when they are unavailable; nothing silently falls back to mock after a failed request.
3. **Projects, project types, objectives, risks, controls, matrix — pending.** Need Django data contracts and server-rendered feature views.
4. **Testing, samples, evidence, sign-offs — pending.** Need confirmed test-step schemas and authorized upload/download operations.
5. **Issues and remediation — pending.** Need backend actions, lifecycle transitions, comments, reminders, and reviewer contracts.
6. **CSV data checks — pending.** Rule contracts are documented in ADR 0001, but upload/run/result HTTP operations are absent.
7. **AI suggestions and run log — pending.** AI feature guidance exists under `docs/ai/`; HTTP request, polling, acceptance, and authorization contracts do not.
8. **Reports, history, admin, global search — pending.** Need authorized Django views and export contracts.
9. **Accessibility, responsive checks, tests, performance — partial prototype work.** Semantic landmarks, keyboard focus, skip link, dialog search, responsive layout, reduced-motion support, and status text are present. Full workflow validation and automated tests remain pending with feature implementation.

## Design choices

- Use the repository's Django/HTMX/Bootstrap direction for the production implementation. The included static prototype is a separate review artifact and does not change the Django stack.
- Keep the demo data visibly marked as synthetic and disconnected. Do not treat its numbers as audit results.
- Render permissions from Django and enforce every operation server-side. The client prototype contains no role switcher and grants no access.
- Keep standard audit workflows usable without AI. Treat AI output as unapproved text until Django confirms an accepted decision.
- Use the approved roles and lifecycle values from ADR 0001 and architecture docs, not values inferred from screen design.

## Unresolved dependencies

1. Django models/migrations for organizations, memberships, projects, project types, audit entities, AI entities, reports, and data checks.
2. Login, active-organization selection, session expiry, CSRF, permission context, and server navigation contracts.
3. Django view/template contracts and route names for the screens in `api-contracts.md`.
4. Confirmed project type JSON schema, test-step JSON schema, and custom-field validation rules.
5. Upload limits, file allowlist, upload status response, authorized download response, and evidence metadata contract.
6. Test sign-off, issue, remediation, AI acceptance, report generation, and history operations and their error responses.
7. Team approval before any replacement of the specified Django frontend architecture with Next.js.
