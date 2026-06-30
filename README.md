# Devin Remediation Control Tower

An **event-driven automation** that turns a backlog of security/quality findings into
**review-ready pull requests**, using the [Devin API](https://docs.devin.ai/api-reference/overview)
as the core remediation primitive.

> A scan files a ticket → Devin fixes it and opens a PR → a dashboard proves it's working.
> No human in the loop between "finding" and "PR ready for review."

Demo repositories:

- Solution: https://github.com/cog-demo-isha/devin-remediation-orchestrator
- Superset fork with seeded/remediated issues: https://github.com/cog-demo-isha/superset-demo

---

## Why this matters

Scanners and static-analysis tools are great at *finding* problems and terrible at
*fixing* them — every finding still lands on an engineer's plate. This system closes that
loop: each eligible finding becomes an autonomous Devin session that reads the code, writes
a scoped fix, makes tests pass, and opens a PR. Findings get remediated **in parallel**,
turning a security/quality backlog into a queue of ready-to-review PRs.

This is the part a linter structurally cannot do, and the reason an *autonomous coding agent*
(not just a scanner or an in-editor copilot) is the right primitive.

---

## Architecture

```
 findings.json ──► seed_issues.py ──► GitHub Issues
                           │                │
                           │                ├─ scoped finding policy output: devin-auto
                           │                └─ vague findings: needs-human-review
                                            │  issues webhook (opened / labeled)
                                            ▼
                                  ┌──────────────────────────┐
                                  │  Orchestrator (FastAPI)   │
                                  │  • POST /webhook/github   │  ← event trigger
                                  │  • POST /v3/.../sessions  │  → start Devin (API)
                                  │  • background poller      │  → GET /v3/.../sessions/{id}
                                  │  • SQLite: issue→session→PR│
                                  └──────────────────────────┘
                                            │
                          Devin works remotely → opens a PR on the fork
                                            ▼
                              Dashboard  /  /api/metrics  /  /api/runs
                       (PRs opened · awaiting review · time-to-PR · needs attention)
```

Devin has **no completion webhook**, so the orchestrator polls the session endpoint and
records status, PR URLs, and Devin's **structured output** (a JSON
contract defined in `app/prompts.py`) — which is what makes the dashboard auditable.

---

## Quick start

### Option A — Simulated (no API key, no credits) — best for reviewers
```bash
cp .env.example .env          # leave DEVIN_API_KEY blank, set DEVIN_MOCK=true
make up                       # or: pip install -r requirements.txt && make dev
make simulate N=4             # fire 4 synthetic findings
open http://localhost:8000    # watch runs go running → PR opened
```
The whole pipeline (webhook → session → poll → PR → metrics) runs against a simulated Devin
that "finishes" each session after ~25s. Nothing external required.

### Option B — Live Devin API
```bash
cp .env.example .env
#   DEVIN_API_KEY=<service user API key>
#   DEVIN_ORG_ID=<org id from Settings → Service Users>
#   DEVIN_MOCK=false
#   GITHUB_TOKEN=<repo-scoped GitHub token>
#   GITHUB_REPO=your-org/superset
make up                          # start the orchestrator
make seed                        # file dependency + scanner findings into the fork as issues
```
Point a GitHub webhook (repo → Settings → Webhooks) at `https://<host>/webhook/github`
for the **Issues** event (use the `WEBHOOK_SECRET` from your `.env`). For local dev, expose
`localhost:8000` with a tunnel (`ngrok`, `cloudflared`) or just run `make seed` and trigger
manually. Each `devin-auto`-labeled issue spins up a Devin session that opens a PR on the fork.
Findings without `devin-auto` remain visible as `needs-human-review` until a human adds the label.

---

## Configuration (`.env`)

| Var | Purpose |
|---|---|
| `DEVIN_API_KEY` / `DEVIN_ORG_ID` / `DEVIN_API_BASE` | Devin service-user auth + org scope |
| `DEVIN_API_VERSION` | `auto` uses v3 when `DEVIN_ORG_ID` is set, legacy v1 otherwise |
| `DEVIN_MOCK` | `true` simulates Devin end-to-end (no key/credits) |
| `MAX_ACU_LIMIT` | per-session cost ceiling |
| `GITHUB_TOKEN` / `GITHUB_REPO` | seed issues into your fork (`owner/repo`) |
| `TARGET_LABEL` | only issues with this label are dispatched (`devin-auto`) |
| `WEBHOOK_SECRET` | GitHub HMAC secret (blank = skip, for local sim) |
| `POLL_INTERVAL_SECONDS` | how often to poll active sessions |
---

## Observability — "how would I know it's working?"

The dashboard (`/`) and `GET /api/metrics` answer that for an engineering leader:

- **PRs opened by Devin** — the headline throughput metric (vs. a human baseline)
- **Awaiting review** — PRs Devin opened that are now at the human review gate
- **Avg time-to-PR** — finding → PR latency, i.e. your remediation SLA
- **Needs attention** — blocked sessions that need human input
- **Active now** — sessions in flight

Per-run rows show whether the run came from policy or a manual label, whether Devin
reported tests/checks, and links straight to each **Devin session** and **PR** with
Devin's structured summary + confidence.

---

## Repo map

```
app/
  main.py        FastAPI: webhook, poller, metrics, dashboard
  devin.py       Devin API client (+ mock mode)
  store.py       SQLite: issue → session → PR
  prompts.py     remediation prompt + structured-output schema
  web/dashboard.html
.github/workflows/finding-policy-labeler.yml
scripts/finding_policy_labeler.py
seed_issues.py   findings.json → GitHub issues (the "scanner")
simulate.py      synthetic webhook firer
findings.json    dependency + static-analysis findings plus policy labels for the demo
```

---

## Next steps (real customer engagement)

- **Trigger off real scan results** — wire `seed_issues.py` to dependency scanners, SonarQube, Fortify, Veracode, or internal scan output on a schedule.
- **Close the product loop** — use Devin **DeepWiki** / **Ask Devin** during scoping and gate merges on **Devin Review**.
- **Expand beyond remediation** — dependency-upgrade trains, framework migrations, flaky-test fixes.
- **Harden** — retries/backoff, per-session ACU budgets, Slack/Teams notifications, persistent metrics store.
