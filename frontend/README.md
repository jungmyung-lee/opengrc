# openGRC frontend demo

This directory contains a standalone, dependency-free UI prototype. Open `index.html` directly in a modern browser, or serve the repository root with any static file server and open `/frontend/`. It demonstrates the workspace shell and portfolio dashboard using synthetic Kestrel Supply Co. data.

The dashboard interactions are intentionally limited to navigation, project filtering, mobile navigation, search, theme preview, and clear notices for operations that need backend contracts. The other sidebar destinations are visible navigation examples; they do not claim that those workflows are implemented or connected. No user, project, audit, or AI data is persisted. The demo has no authentication, authorization, tenant switching, API connection, or data uploads.

## Architecture decision

The repository's [architecture](../docs/architecture.md) and [contribution guide](../CONTRIBUTING.md) specify server-rendered Django templates, HTMX, Bootstrap 5, and no JavaScript build step. They explicitly describe Next.js as a proposed architecture that requires team approval. This prototype therefore does not introduce Next.js, alter Django, or change the project stack. The standalone directory is a reviewable design prototype; production screens should be implemented in the agreed Django frontend once the backend views, template context, and contracts exist.

## Files

- `index.html`: accessible dashboard markup and navigation shell.
- `src/styles.css`: responsive light/dark design tokens and component styles.
- `src/app.js`: small, dependency-free demo interactions.
- `../docs/frontend/implementation-plan.md`: phased plan and current boundary.
- `../docs/frontend/api-contracts.md`: confirmed decisions and operations still needing backend confirmation.
- `../docs/frontend/route-entity-mapping.md`: proposed screen-to-domain mapping.

No production metrics are represented. Values, people, projects, dates, activity, and counts on the dashboard are illustrative synthetic content.
