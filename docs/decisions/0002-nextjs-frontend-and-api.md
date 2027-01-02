# ADR 0002: Next.js frontend and the Django API

Status: D1 decided by the mentor (messages of 2026-12-24 and 2026-12-25). D2-D8 are **proposed** by the Data lead and need agreement from Backend (Harshal) and Frontend (Muqhtadeer) before they become Decided.
Owners: Frontend (screens, API client), Backend (API, auth, permissions).

## 1. Context

The first plan was a server-rendered Django app (Django templates, HTMX, Bootstrap 5). The mentor changed it: "please use Next js for frontend, try to use libraries like Shadcn" (2026-12-24, 8:56 PM), confirmed with "Yes" when asked whether the change was official (11:04 PM), and again on 2026-12-25 ("Yes do it using next js") when the Frontend developer asked whether to start building.

A separate Next.js app means the Django project becomes an API. The brief does not cover this, so the points below that the mentor did not mention are our proposals and say so.

## 2. Decisions

### D1. Frontend is Next.js with shadcn/ui (Decided, mentor)

The browser UI is a Next.js app with shadcn/ui, in `frontend/`. Django templates, HTMX and Bootstrap are no longer used for application pages. README, CONTRIBUTING and `docs/architecture.md` are updated to match.

### D2. The backend is a JSON API under `/api/` (Proposed)

- Django REST framework. Plain Django JSON views would also work; Backend confirms the choice.
- ADR 0001 D8 still holds under the prefix: flat URLs, integer ids, an id in a URL grants nothing. Example: `/api/projects/<id>/data/`.
- Optional: publish an OpenAPI schema (drf-spectacular) so Frontend can generate TypeScript types and the two sides cannot drift apart silently.

### D3. Sign-in uses the Django session cookie, through a same-origin proxy (Proposed)

- Next.js forwards `/api/*` to the `web` service, so the browser talks to one origin. No CORS, and the cookie stays `HttpOnly`.
- CSRF: the session cookie is `HttpOnly`, so JavaScript never reads it. The CSRF cookie is not `HttpOnly`: the client reads that cookie and sends the same value as the `X-CSRFToken` header on unsafe requests, and Django checks the two match. The API client must implement this header; it cannot rely on the session cookie alone.
- Endpoints: login, logout, `GET /api/me/` (user, memberships, active organization, role), switch organization.
- Why not tokens (for example JWT): they add storage, refresh and revocation work, and the active organization already lives in the session (ADR 0001, architecture "Active organization"). Both approaches re-check the membership on every request, so a user set to `inactive` or `leaver` loses access at once either way.

### D4. Permissions are enforced only on the server (Proposed)

Every protected endpoint checks permissions using `can()`, passing the relevant resource when applicable, and enforces organization and resource access scoping (`request.organization`). Responses carry what the current user may do so the UI can hide buttons. The frontend never decides access.

### D5. Errors and status codes (Proposed)

JSON `{"detail": ...}`. 401 not signed in. 404 for another organization's record and for an unassigned project (ADR 0001 D2/D3: no existence leak). 403 only when the record is visible but the action is not allowed. 400 with field errors for invalid input.

### D6. AI runs are asynchronous in the UI (Proposed)

An endpoint queues the run (`ai.tasks.enqueue_ai_feature`) and returns the `AIRun` id; the screen polls the run status. A suggestion is saved as a domain record only after the user accepts or edits it through an explicit endpoint ("AI only suggests"). AI and evidence text is rendered as text, never as HTML.

### D7. Repo layout, tooling and CI (Proposed)

- `frontend/` at the repository root. TypeScript and ESLint. One package manager chosen by Frontend, with its lock file committed.
- `docker-compose.yml` gets a `frontend` service, so `docker compose up` still starts everything.
- CI gets a `frontend` job: install, lint, type check, build. CI never calls Groq, and nothing in the frontend job needs a secret.
- `templates/` and `static/` stay for the Django admin and emails only.

### D8. The Django admin stays (Proposed)

It remains at `/admin/` on `web` as the operator tool (ADR 0001 D2). It is not the organization admin UI; that is a Next.js screen backed by the API.

## 3. Consequences

- Backend owns the API contract; Frontend owns everything in `frontend/`. A change to a response shape is announced in the team chat before it merges.
- Backend adds Django REST framework and the API base (login, logout, `me`, switch organization) before Frontend can build real screens. Until then Frontend works with mocked responses.
- Setup instructions (`README`, `CONTRIBUTING`) change again when the `frontend` service lands in `docker-compose.yml` (new port for the app).
- Isolation and role tests now run against API endpoints.

## 4. Open questions

1. DRF or plain Django JSON views? (Backend)
2. Session cookie behind a proxy (D3) or tokens? (Backend and Frontend)
3. Package manager and Node version for `frontend/`. (Frontend)
4. Does the Next.js proxy accept our CSV and evidence upload sizes? Test early with real files. (Frontend)
5. Generate TypeScript types from an OpenAPI schema, or write them by hand? (Frontend and Backend)
