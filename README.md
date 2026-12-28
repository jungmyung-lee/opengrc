# openGRC

A self-hosted web app that an internal audit team uses to run one audit from start to
finish: plan, test controls against evidence, log issues, track fixes, and export the report.
AI drafts the routine writing; a person accepts or edits every draft before it is saved.

Demo company: **Kestrel Supply Co.** (synthetic data only).

## Quick start

Requires Git and Docker Desktop.

```bash
cp .env.example .env
docker compose up --build
docker compose run --rm web python manage.py seed_demo --seed 42   # or: make seed
```

| What | URL |
|---|---|
| App (Django today; the Next.js frontend will be a separate service) | http://localhost:8000 |
| Test inbox (Mailpit) | http://localhost:8025 |

Port 8000 is the Django app for now. Once the Next.js frontend lands it runs as a separate service
on its own port, and Django stays the API behind it.

`docker compose up` starts the database, runs the migrations once, then starts the web server and the
background worker (django-q2). The worker does not auto-reload: after changing task code run
`docker compose restart worker`.

> The app starts once the Django project (`config/`, `manage.py`) is in the repo.
> Until then, `docker compose up` has nothing to run.

To start completely fresh (this deletes all local data): `make reset`, or
`docker compose down -v` followed by the two commands above.

## Stack

Frontend: Next.js with shadcn/ui. Backend: Python 3.12, Django 5.2 (REST API), PostgreSQL + pgvector,
django-q2, Groq free tier for AI, a local embedding model for similar issues.
See `docs/decisions/0002-nextjs-frontend-and-api.md`.

## Working on the project

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Useful commands: `make help` (or see the table in CONTRIBUTING.md if you do not have `make`).

**Branching:** `main` plus short-lived feature branches and pull requests. We deliberately have no `develop` branch: nothing here is deployed, so there is no "released code" to keep apart from "work in progress", and an extra branch would only add one more merge (and one more way to submit a stale `main`). `main` is protected by a ruleset (pull request, one approval, green CI), so it already plays the safety role a `develop` branch would. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Deliverables checklist

- [ ] Repository with full commit history
- [ ] App runs from `docker compose up` + `python manage.py seed_demo --seed 42`
- [ ] [ai/SCORES.md](ai/SCORES.md): each AI feature's score against its pass mark
- [ ] [Architecture page](docs/architecture.md)
- [ ] One page per AI feature (7) in [docs/ai/](docs/ai/)
- [ ] [User guide](docs/user-guide.md)
- [ ] Recorded demo (max 20 minutes) on a fresh seed, following the [demo script](docs/demo-script.md)
- [ ] CI green (lint, tests >= 70% coverage per app, secrets scan)

## Before submitting (final week)

- [ ] `STRICT: "true"` at the top of `.github/workflows/ci.yml` (no skipped CI checks)
- [ ] Tests exist for roles, organization isolation and the seed (CI enforces this in STRICT mode)
- [ ] `make reset` then the whole demo script runs with no errors and no manual database fixes
- [ ] Every AI feature meets its pass mark in `ai/SCORES.md`
