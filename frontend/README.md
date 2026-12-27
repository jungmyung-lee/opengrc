# openGRC frontend demo

Standalone Next.js App Router frontend for a synthetic internal audit workspace. It has no dependency on Django, API endpoints, a database, or external AI services. Displayed records are fictional and saved in browser local storage.

## Stack

Next.js 16, React 19, TypeScript, Tailwind CSS 4, Lucide, TanStack Query/Table, React Hook Form, Zod, Recharts, Sonner, Vitest, and React Testing Library. The current screens use typed React state and an isolated mock store; TanStack dependencies are available for service-backed query hooks as feature screens are added.

## Run locally

Use Node.js 20.19 or later in the 20.x line, or Node.js 22.12 or later.

```bash
npm install
npm run dev
```

Open http://localhost:3000. Commands: `npm run lint`, `npm run typecheck`, `npm run build`.
Development builds use `.next-dev`; production builds use `.next`, so running a production build does not replace files used by the development server.

## Demo accounts

Use the account selector at the bottom of the sidebar to preview active synthetic memberships in each organization. Kestrel Supply Co. includes Admin, Project Manager, Auditor, Viewer (inactive), and Business User memberships. Northstar Components provides a second tenant and a dual-organization user. Inactive and leaver memberships cannot enter the workspace. Frontend role previews are demonstrations, not security controls.

## Current features

- Organization switching with project context reset and two tenant datasets.
- Active demo account and role switching.
- Role-aware dashboard summaries, connected projects, issues, actions, members, activity, and AI suggestion review.
- Project search and creation; action lifecycle demonstration; AI decision with original payload preserved.
- Responsive navigation, tables, charts, keyboard focus, and local reset.

## Mock data and API migration

Domain interfaces and enum values live in `src/lib/domain.ts`; connected synthetic records are seeded there. `src/lib/mock-store.ts` owns browser persistence and can be replaced by API service implementations. Keep UI-facing service signatures and typed domain models stable when changing transport. Move server state to TanStack Query hooks and map Django REST responses through adapters; do not make components depend on storage paths or database serialization. Membership actor references use string `Id` so bigint IDs can be serialized without JavaScript precision loss.

## Folder map

- `src/app/`: Next.js route and global styles.
- `src/components/workspace.tsx`: workspace state and feature composition.
- `src/components/layout/`: sidebar and navigation configuration.
- `src/components/ui/`: reusable presentation components.
- `src/features/`: dashboard, projects, issues, actions, members, AI review, history, and settings screens. Each feature owns its screen components.
- `src/lib/domain.ts`: domain models, enums, labels, and synthetic seed.
- `src/lib/mock-store.ts`: browser-only demo persistence.
- `src/lib/format.ts`: shared display formatting.

Styles live in `src/app/globals.css`. Screen transitions and hover effects respect the system reduced-motion setting. Run `npm test` for the existing mock data checks, and `npm run lint`, `npm run typecheck`, and `npm run build` before delivery.

The repository-level Django application is untouched by this frontend demo.
