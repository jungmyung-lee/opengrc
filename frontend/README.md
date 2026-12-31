# openGRC frontend demo

Next.js App Router frontend for an internal audit workspace. The default demo runs offline with synthetic records in browser local storage and a separate, tab-scoped mock session.

## Stack

Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Lucide, TanStack Query/Table, React Hook Form, Zod, Recharts, Sonner, Vitest, and React Testing Library. TanStack Query manages the session and organization-specific workspace. The mock adapter keeps synthetic records in browser storage. Playwright and axe check the production build in Chromium.

## Run locally

Use Node.js 20.19 or later in the 20.x line, or Node.js 22.12 or later.

```bash
npm ci
npm run dev
```

Open http://localhost:3000. Commands: `npm run lint`, `npm run typecheck`, `npm run build`.
Development builds use `.next-dev`; production builds use `.next`, so running a production build does not replace files used by the development server.

## Shared UI

`components.json` configures [shadcn/ui](https://ui.shadcn.com/docs/installation/next) for the Next.js App Router, TypeScript and the New York style. Import `Button` and `Input` from `@/components/ui/button` and `@/components/ui/input`. The Tailwind theme in `src/app/globals.css` maps their colors to the workspace palette.

From `frontend/`, run `npx shadcn@4.24.1 info` to inspect the setup. Preview additions with `npx shadcn@4.24.1 add label --dry-run`, then omit `--dry-run` to add the component. Review generated imports and use `cn` from `@/lib/utils` to merge classes on all supported Node versions.

## Demo accounts

Open `/login` and sign in with the prefilled `alex@kestrel.demo` and password `demo`. Choose an organization to preview the same user as Project Manager in Kestrel or Viewer in Northstar. Single active memberships go directly to the workspace. Only the current user's active memberships appear in the organization switcher. Sign out from the sidebar.

Use the account selector at the bottom of the sidebar to preview active synthetic memberships in each organization. Kestrel Supply Co. includes Admin, Project Manager, Auditor, Viewer (inactive), and Business User memberships. Northstar Components provides a second tenant and a dual-organization user. Inactive and leaver memberships cannot enter the workspace. Frontend role previews are demonstrations, not security controls.

## Current features

- Organization switching with project context reset and two tenant datasets.
- Active demo account and role switching.
- Role-aware dashboard summaries, connected projects, issues, actions, members, activity, and AI suggestion review.
- Project search and creation; action lifecycle demonstration; AI decision with original payload preserved.
- Responsive navigation, tables, charts, keyboard focus, and local reset.

## Mock data and API migration

The shared client in `src/lib/api/` supplies the session and workspace operations. The view models are internal to the UI. With `NEXT_PUBLIC_API_MODE=mock` (default), the mock adapter uses synthetic data. Other values select a Django adapter that reports missing bindings until the backend confirms operations. Supply the adapter and a confirmed CSRF bootstrap path to `djangoClient` in `src/lib/api/index.ts`. The browser uses same-origin cookies and reads only the CSRF token for writes.

Set the server-only `DJANGO_API_ORIGIN` to the trusted Django origin to enable the optional Next.js proxy at `/api/*`. Keep origin and cookie settings consistent with the public frontend origin in deployment. No Django JSON routes are assumed. A live failure never falls back to mock data.

Domain interfaces and enum values live in `src/lib/domain.ts`; connected synthetic records are seeded there. `src/lib/mock-store.ts` owns browser persistence and can be replaced by API service implementations. Membership actor references use string `Id` so bigint IDs can be serialized without JavaScript precision loss.

## Project types

The synthetic configurations in `src/lib/api/mock-types.ts` are frontend examples. Project types belong to one organization. Select a type in **New project** to change the labels, integer rating scale, test rounds and custom fields. Changing types clears incompatible inputs. Expand the type in the project register to review the saved values.

## Access and project teams

The mock adapter mirrors the ADR 0001 matrix and checks the active membership again on each operation. Django remains responsible for enforcing permissions in live mode. Admins can manage memberships, including role changes, status changes and explicit rehire with reasons. Admins and assigned project managers can open **Team** on the project register. Assignment, removal and membership changes appear in the scoped activity log. A project manager who creates a project is assigned automatically.

The project team removal control and the sample action transitions are mock workflows pending the API contracts. Review actions and navigation come from the client view model. Business users see their own issues and actions. They have no project register or project search.

## OpenAPI integration

When the backend publishes its approved OpenAPI document, save the export as `frontend/openapi.json`. From `frontend/`, run `npm run api:generate` and commit the schema and `src/lib/api/generated.d.ts` together. The script uses a pinned version of openapi-typescript through npm. Use the generated `paths` and `components` types in the Django adapter to map confirmed operations to the UI models. Keep the mock configuration separate.

CI runs `npm run api:check`. This check defers while both files are absent and fails if one is missing or the types are stale. It compares the checked-in pair. Automated retrieval of the backend schema depends on a confirmed export process.

## Folder map

- `src/app/`: Next.js route and global styles.
- `src/components/workspace.tsx`: workspace state and feature composition.
- `src/components/layout/`: sidebar and navigation configuration.
- `src/components/ui/`: reusable presentation components.
- `src/features/`: authentication, dashboard, projects, issues, actions, members, AI review, history, and settings screens. Each feature owns its screen components.
- `src/lib/api/` supplies client operations, mock adapters and the Django transport.
- `src/lib/domain.ts`: domain models, enums, labels, and synthetic seed.
- `src/lib/mock-store.ts`: browser-only demo persistence.
- `src/lib/format.ts`: shared display formatting.

Shared styles live in `src/app/globals.css`, which imports `src/components/layout/workspace.css` and `src/features/dashboard/dashboard.css`. Screen transitions and hover effects respect the system reduced-motion setting.

## Frontend checks

Run the following from `frontend/` after `npm ci`. Use mock mode for the browser suite. On Linux CI, add `--with-deps` to the browser install command.

```bash
npm run api:check
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install --only-shell chromium
npm run test:e2e
```

The browser suite starts the production build on `127.0.0.1:3211` with isolated browser storage. It checks login, workspace isolation, keyboard focus, charts, project creation, team assignment and membership management at desktop, tablet and phone sizes. It runs automated WCAG 2.0 and 2.1 A and AA checks on selected screens. Include manual keyboard and screen reader testing in release reviews.
