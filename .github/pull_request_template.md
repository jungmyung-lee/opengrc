## What and why
<!-- One or two sentences. Link the issue if there is one: Closes #12 -->

## How I tested it
<!-- Commands you ran, or screens you clicked through. -->

## Checklist
- [ ] I merged the latest `main` into my branch right before opening / merging this PR
- [ ] `make lint` and `make test` pass locally
- [ ] No secrets, `.env` files or real data in the diff
- [ ] Model changes: the migration is included, I announced it in the team chat, and I did not edit a migration that is already on `main`
- [ ] `make seed` still works (if I touched models or seed data)
- [ ] AI changes: tests mock Groq; nothing calls the real API
- [ ] Docs updated if behaviour changed
