# Contributing to openGRC

Short rules so four people can work in one repo without stepping on each other.
If something here does not work for the team, change it with a PR.

## The golden rules

1. **Never commit directly to `main`.** Work on a branch, open a pull request (PR).
2. **Docker is the source of truth.** If it works in `docker compose`, it works. Your local Python version does not matter.
3. **Never commit secrets.** No API keys, no `.env`. Use `.env.example` for the list of settings.
4. **Never rewrite shared history.** No `git push --force` on `main`. The final repo must keep its full commit history.
5. **Small PRs, merged fast.** Aim for under one day of work per PR. Old branches cause the worst conflicts.

## One-time setup

You need Git and Docker Desktop. **Windows:** use Docker Desktop with the WSL2 backend and run the commands in Git Bash or WSL.

```bash
git clone <repo-url>
cd opengrc
cp .env.example .env        # then edit .env if needed (put your own Groq key here, never in Git)
docker compose up --build   # app: http://localhost:8000   test inbox: http://localhost:8025
```

Optional, for editor autocomplete (needs Python 3.12; `uv` can download it for you):

```bash
pip install uv
uv venv --python 3.12
source .venv/bin/activate              # Windows (Git Bash): source .venv/Scripts/activate
uv pip install -r requirements.txt -r requirements-dev.txt
pip install pre-commit && pre-commit install   # auto-format on every commit
```

### Commands

`make help` lists the shortcuts. If you do not have `make` (common on Windows), run the Docker command directly:

| Task | With make | Without make |
|---|---|---|
| Start the app | `make up` | `docker compose up --build` |
| Run tests | `make test` | `docker compose run --rm web pytest` |
| Lint and format check | `make lint` | `docker compose run --rm web sh -c "ruff check . && ruff format --check ."` |
| Auto-fix formatting | `make format` | `docker compose run --rm web sh -c "ruff check --fix . && ruff format ."` |
| Load the demo data | `make seed` | `docker compose run --rm web python manage.py seed_demo --seed 42` |
| Wipe everything and start fresh | `make reset` | `docker compose down -v` then `docker compose up -d --build` then the seed command |

## Daily workflow

```bash
git checkout main
git pull origin main                     # 1. start from the latest main
git checkout -b feature/frontend-login   # 2. one branch per task
# ... edit, then:
make lint && make test                   # 3. check before you push
git add <files>
git commit -m "feat(frontend): add login page"
git push -u origin feature/frontend-login
# 4. open a PR on GitHub, ask a teammate to review
```

**Bring in the latest `main` often**: at the start of each day, right before you create a migration, and right before you merge. On your feature branch:

```bash
git fetch origin            # download what is new on GitHub (changes nothing yet)
git merge origin/main       # merge the latest main into your branch (use merge, not rebase)
# fix conflicts if any, run the tests, then:
git push
```

**Branch names:** `feature/<area>-<short-name>`, `fix/<short-name>`, `docs/<short-name>`.
**Commit messages:** `feat:`, `fix:`, `docs:`, `test:`, `chore:` + a short sentence.

## Pull requests

- CI must be green and **one teammate must approve** before merging.
- Merge with **"Create a merge commit"** (not squash, not rebase). It keeps everyone's individual commits and names, and the spec asks for the full commit history.
- Delete the branch after merging.
- **GitHub enforces these rules on `main`** (see "Branch protection" below), so you cannot merge a PR that breaks them.
- **If GitHub says "This branch is out-of-date":** another PR was merged first. Click **Update branch** (keep the default, a merge) or run `git fetch origin` and `git merge origin/main` on your branch, push, and wait for green CI again. This is on purpose: two PRs can each pass CI and still break `main` once combined. CI also runs on every push to `main`, so if `main` is ever broken, fixing it is the top priority.
- Reviewing: read the diff, run it if the change is risky, comment kindly and specifically.

### Branch protection

The repo is **public** (the mentor said this is fine), and `main` is protected by the ruleset `protect-main` (Settings → Rules → Rulesets). It enforces:
- Changes only through a **pull request**: no direct pushes, no force pushes, `main` cannot be deleted.
- **1 approval** from a teammate. You cannot approve your own PR.
- The checks `lint`, `test` and `secrets-scan` must pass, and the branch must be **up to date** with `main`.
- Only **"Create a merge commit"** is allowed as the merge method (the spec asks for the full commit history).

### The repo is public, so be careful

Everything in the history is visible to everyone, forever. Deleting a file in a later commit does not remove it from history.
- Never commit `.env`, API keys (Groq) or tokens. Keep them in your local `.env`, which is git-ignored.
- Only synthetic data (Kestrel Supply Co.), never real company data.
- GitHub **secret scanning** and **push protection** are turned on, and CI runs a secrets scan. If a key ever leaks, **revoke it first**, then tell the team.

## Who works where (proposal, to be agreed with the mentor)

| Area | Owns | Mostly edits |
|---|---|---|
| Backend | users, organizations, roles, projects, the audit flow, reports | `apps/accounts/`, `apps/audits/`, `config/` |
| Data | CSV data checks and their results, the seed command, planted problems, answer keys | `apps/data_checks/`, the seed command, `ai/eval/` data |
| AI | AI runs and drafts, embeddings, prompts, schemas, scorer, `SCORES.md` | `ai/` (a top-level Django app, **not** `apps/ai/`), `docs/ai/` |
| Frontend | Next.js app, shadcn/ui components, styling, API client | `frontend/` |

- **Each Django app has one owner.** Only the owner creates migrations for it. If you need a new column or table in someone else's app, ask in the team chat first.
- **Shared hot spots:** `config/settings.py`, `config/urls.py`, `requirements*.in`. Keep changes there tiny and merge them quickly.
- Line endings are forced to LF by `.gitattributes`, so Windows and Mac teammates do not create fake changes. Do not turn that off.

### Django migrations (the #1 source of pain)

**Before you start**
- Agree on the tables (the ERD) as a team before building. Keep it simple and update it when it changes.
- The **user model** (with organization and role) is decided in the very first PR. Changing it later is very painful.
- Before creating a migration: `git fetch origin && git merge origin/main`, then `make makemigrations`. Commit the model change and its migration in the **same PR**.
- Say in the team chat when you change a model.
- A foreign key to another app creates a migration dependency. Depend only on migrations that are already on `main`.
- Never edit or delete a migration that is already on `main`.

**Two migrations with the same number (a conflict). What to do depends on the situation:**

| Situation | What to do |
|---|---|
| Mine is not applied to my database and not shared | Delete my migration file, merge `origin/main`, run `makemigrations` again. History stays a straight line. |
| Mine is already applied to my local database | First undo it: `python manage.py migrate <app> <previous migration number>` (or reset your local data with `make reset`). Then delete the file, merge `origin/main`, run `makemigrations` again. |
| Mine is already shared with a teammate | Talk to them first, then do the same as above together. |
| Both are already on `main` | Keep both files. Run `python manage.py makemigrations --merge`. If both people changed the same column differently, fix it by hand. |
| My migration contains hand-written data or SQL | Do **not** delete and regenerate it blindly. Keep that logic and move it into the new file. |

### Dependencies

- Add a package by editing `requirements.in` (or `requirements-dev.in`), then run `make lock` and commit **both** the `.in` and the generated `.txt` files. Never edit the `.txt` files by hand.
- If two PRs both add packages and the `.txt` files conflict: fix the `.in` files first (keep both additions), then run `make lock` again. Do not hand-merge the `.txt` files.
- Anything the demo needs at run time (for example `Faker` for `seed_demo`) goes in `requirements.in`, not the dev file.

## Tests and CI

CI runs on every PR and every push to `main`: lint (`ruff`), Django checks, a missing-migration check, **migrations on a real PostgreSQL with pgvector**, the **seed**, the tests with **>= 70% coverage per app**, and a secrets scan.

- Write tests for what you build. Role rules and organization isolation **must** have tests. Mark them: `@pytest.mark.roles`, `@pytest.mark.isolation`. Tests for the seed use `@pytest.mark.seed`.
- **Tests never call Groq.** Mock the AI client. `conftest.py` makes a test fail if it tries to reach Groq. Real AI scoring runs locally, never in CI.
- The first PR with `manage.py` must include at least one test, otherwise CI fails with "no tests ran".

### STRICT mode (read this)

At the top of `.github/workflows/ci.yml` there is `STRICT: "false"`. While it is `"false"`, checks for things that do not exist yet (`manage.py`, `seed_demo`, role/isolation/seed tests) only print a warning, so early PRs are not blocked. **When `seed_demo` and those tests exist (target: end of week 2), someone changes it to `"true"`.** From then on a missing piece fails CI. It stays `"true"` until submission. Before submitting, check that it is `"true"`.

### Rules for the seed command (Data owner)

`python manage.py seed_demo --seed 42` is a spec deliverable. It must:
- **Rebuild** Kestrel Supply Co. **and** the second organization from scratch, giving the same result every time. Use the seed for all random choices and fixed dates (not `now()`), so two runs are identical.
- Be **idempotent**: run twice, the data does not double. Prove it with a `@pytest.mark.seed` test that compares **content**, not just "no error": row counts per table, no duplicate records, key amounts and fields, the planted problems, and that both organizations are still separate. Compare content, not database IDs or timestamps.
- Never call Groq and never need the internet, except to compute embeddings. Accept `--skip-embeddings` (CI uses it to stay fast). Without the flag the command computes them, so the demo works after `docker compose up` + the seed command alone.
- Write the **answer keys** where only the scorer reads them (for example `ai/eval/answer_keys/*.json`). App code never reads them. Do not name them `*.key`: that pattern is git-ignored.

## Secrets

- If you ever commit a key by accident, tell the team immediately. **Rotate the key** (create a new one and delete the old one). Deleting the commit is not enough.
- Each person uses their own free Groq key in their own `.env`. Do not share keys in chat.

## Proposed repo layout

```
config/            Django project (settings, urls, wsgi)
apps/<name>/       Django apps: accounts, audits, data_checks, ...
ai/                Django app for AI (runs, drafts, embeddings), prompts, schemas, eval/, SCORES.md
frontend/          Next.js app (TypeScript, shadcn/ui); calls the Django API under /api/
templates/ static/ Django admin and email templates and static files only (no application pages)
scripts/           Small helper scripts
docs/              Architecture page, demo script, one page per AI feature (docs/ai/), user guide
```

If the team picks different names, update `pyproject.toml` (`DJANGO_SETTINGS_MODULE`, coverage `source`), the `config.wsgi` line in `Dockerfile`, and `app_name()` in `scripts/check_coverage_per_app.py`.
