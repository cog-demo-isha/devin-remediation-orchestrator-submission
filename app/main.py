"""Event-driven remediation orchestrator.

Flow:  GitHub issue (labeled `devin-auto`) --webhook--> create Devin session
       --background poller--> Devin opens a PR --> dashboard shows it.

Run:   uvicorn app.main:app --reload
"""
import asyncio
import hashlib
import hmac
import json
import os
from datetime import datetime

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from . import config, devin, store
from .prompts import REMEDIATION_SCHEMA, build_prompt

app = FastAPI(title="Devin Remediation Orchestrator")
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")


@app.on_event("startup")
async def _startup():
    store.init_db()
    asyncio.create_task(_poller_loop())


# ---------------------------------------------------------------------------
# Inbound event: GitHub `issues` webhook
# ---------------------------------------------------------------------------
def _verify_signature(secret, body, signature):
    if not secret:
        return True  # no secret configured -> skip (simulate-friendly)
    if not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str = Header(default=None),
    x_github_event: str = Header(default=None),
):
    raw = await request.body()
    if not _verify_signature(config.WEBHOOK_SECRET, raw, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="bad signature")

    payload = json.loads(raw or b"{}")
    if x_github_event and x_github_event != "issues":
        return {"skipped": f"event {x_github_event}"}

    action = payload.get("action")
    issue = payload.get("issue")
    if action not in ("opened", "labeled") or not issue:
        return {"skipped": f"action {action}"}

    labels = [l.get("name") for l in issue.get("labels", [])]
    if config.TARGET_LABEL and config.TARGET_LABEL not in labels:
        return {"skipped": f"missing label {config.TARGET_LABEL}"}

    return await _dispatch_issue(issue)


async def _dispatch_issue(issue):
    number = issue.get("number")
    title = issue.get("title", "")
    body = issue.get("body", "") or ""
    url = issue.get("html_url", "")
    labels = {label.get("name") for label in issue.get("labels", [])}
    gate_source = (
        "policy"
        if "policy:auto-approved" in labels
        else "manual"
        if config.TARGET_LABEL in labels
        else "unknown"
    )

    # Idempotency: `opened` and `labeled` can both fire for the same issue.
    if store.get_run_by_issue(number):
        return {"status": "already_dispatched", "issue": number}

    prompt = build_prompt(number, title, body, url)
    session = await devin.create_session(
        prompt=prompt,
        structured_output_schema=REMEDIATION_SCHEMA,
        tags=["superset", "auto-remediation", f"issue-{number}"],
        title=f"Remediate #{number}: {title}"[:120],
    )
    store.create_run(
        number,
        title,
        url,
        session["session_id"],
        session.get("url", ""),
        gate_source=gate_source,
    )
    return {
        "status": "dispatched",
        "issue": number,
        "session_id": session["session_id"],
        "session_url": session.get("url"),
    }


# ---------------------------------------------------------------------------
# Background poller: Devin has no completion webhook, so we poll each session.
# ---------------------------------------------------------------------------
def _map_status(status_enum):
    # v1 uses status_enum; v3 uses status_detail. Normalize both into dashboard states.
    return {
        "new": "running",
        "claimed": "running",
        "running": "running",
        "working": "running",
        "resuming": "running",
        "finished": "finished",
        "exit": "finished",
        "waiting_for_user": "needs_attention",
        "waiting_for_approval": "needs_attention",
        "expired": "failed",
        "blocked": "needs_attention",
        "suspended": "needs_attention",
        "usage_limit_exceeded": "failed",
        "out_of_credits": "failed",
        "out_of_quota": "failed",
        "no_quota_allocation": "failed",
        "payment_declined": "failed",
        "org_usage_limit_exceeded": "failed",
        "total_session_limit_exceeded": "failed",
        "error": "failed",
    }.get(status_enum, "running")


async def _poll_once():
    for run in store.get_active_runs():
        try:
            data = await devin.get_session(run["session_id"])
        except Exception as e:  # surface API errors on the run rather than crashing the loop
            store.update_run(run["session_id"], status="error", status_enum=str(e)[:200])
            continue

        status_enum = data.get("status_enum") or data.get("status_detail") or data.get("status") or ""
        so = data.get("structured_output") or {}
        pull_requests = data.get("pull_requests") or []
        pr = (
            (data.get("pull_request") or {}).get("url")
            or (pull_requests[0].get("pr_url") if pull_requests else None)
            or so.get("pr_url")
        )

        mapped_status = _map_status(status_enum)
        if pr and so.get("remediated") is True:
            # Devin may report waiting_for_user after opening a PR because it is
            # waiting for review. The dashboard treats that as the human review gate.
            mapped_status = "finished"

        fields = {"status": mapped_status, "status_enum": status_enum}
        if pr:
            fields["pr_url"] = pr
        if so:
            fields["structured_output"] = json.dumps(so)
            if "remediated" in so:
                fields["remediated"] = 1 if so.get("remediated") else 0
            if "confidence" in so:
                fields["confidence"] = so.get("confidence")
        # Finished with a PR but no explicit flag -> treat as remediated.
        if fields["status"] == "finished" and "remediated" not in fields and pr:
            fields["remediated"] = 1

        store.update_run(run["session_id"], **fields)


async def _poller_loop():
    while True:
        try:
            await _poll_once()
        except Exception:
            pass
        await asyncio.sleep(config.POLL_INTERVAL_SECONDS)


# ---------------------------------------------------------------------------
# Observability API + dashboard
# ---------------------------------------------------------------------------
@app.get("/api/runs")
async def api_runs():
    runs = store.list_runs()
    for r in runs:
        if r.get("structured_output"):
            try:
                r["structured_output"] = json.loads(r["structured_output"])
            except Exception:
                pass
        if not r.get("gate_source"):
            r["gate_source"] = "policy" if "CVE-" in (r.get("issue_title") or "") else "unknown"
    return runs


@app.get("/api/metrics")
async def api_metrics():
    runs = store.list_runs()
    finished = sum(1 for r in runs if r["status"] == "finished")
    failed = sum(1 for r in runs if r["status"] in ("failed", "error"))
    needs_attention = sum(
        1 for r in runs if r["status"] in ("failed", "error", "needs_attention")
    )
    prs_opened = sum(1 for r in runs if r.get("pr_url"))
    # The dashboard stops at the human review gate: Devin has finished and
    # opened a PR, but the team still owns review and merge.
    awaiting_review = sum(
        1 for r in runs if r["status"] == "finished" and r.get("pr_url")
    )
    remediated = sum(1 for r in runs if r.get("remediated") == 1)

    durations = []
    for r in runs:
        if r["status"] == "finished" and r.get("created_at") and r.get("updated_at"):
            try:
                c = datetime.fromisoformat(r["created_at"])
                u = datetime.fromisoformat(r["updated_at"])
                durations.append((u - c).total_seconds())
            except Exception:
                pass

    return {
        "total": len(runs),
        "running": sum(1 for r in runs if r["status"] == "running"),
        "finished": finished,
        "failed": failed,
        "needs_attention": needs_attention,
        "prs_opened": prs_opened,
        "awaiting_review": awaiting_review,
        # Kept for older dashboard/API clients; no longer displayed as a top-line tile.
        "remediated": remediated,
        "avg_mttr_seconds": round(sum(durations) / len(durations), 1) if durations else 0.0,
    }


@app.get("/", response_class=HTMLResponse)
@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    return FileResponse(os.path.join(WEB_DIR, "dashboard.html"))


@app.get("/health")
async def health():
    return {"ok": True, "mock": config.DEVIN_MOCK}
