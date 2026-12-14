# End-to-end tests

Full-system scenarios across the running web app and API (later milestones:
login, advisory delivery, warning subscriptions).

Planned tooling once user flows exist:

- **API level:** `httpx` against a fully migrated stack started via
  `docker compose up`.
- **Browser level:** Playwright driving the Next.js app.

Not implemented in Milestone 1 — deliberately. Writing E2E tests against
placeholder screens would test nothing real.
