"""Thin async client for the Devin API with a built-in mock mode.

Real calls:  POST /v3/organizations/{org_id}/sessions
             GET  /v3/organizations/{org_id}/sessions/{id}
             Falls back to legacy v1 when configured with a legacy key.
Mock mode:   simulated sessions that "finish" after a few seconds so the whole
             dashboard lights up without an API key or ACUs.

Devin has no completion webhook, so the orchestrator polls get_session().
"""
import time

import httpx

from . import config

# --- mock state ------------------------------------------------------------
_MOCK_REGISTRY = {}          # session_id -> monotonic start time
_MOCK_DURATION_SECONDS = 25  # how long a mock session "works" before finishing
_mock_counter = 0


def _headers():
    return {
        "Authorization": f"Bearer {config.DEVIN_API_KEY}",
        "Content-Type": "application/json",
    }


def _api_version():
    if config.DEVIN_API_VERSION in ("v1", "v3"):
        return config.DEVIN_API_VERSION
    if config.DEVIN_ORG_ID or config.DEVIN_API_KEY.startswith("cog_"):
        return "v3"
    return "v1"


def _v3_org_base():
    if not config.DEVIN_ORG_ID:
        raise RuntimeError("Set DEVIN_ORG_ID when using Devin API v3 / cog_ keys.")
    return f"{config.DEVIN_API_BASE}/v3/organizations/{config.DEVIN_ORG_ID}"


async def create_session(prompt, structured_output_schema=None, tags=None, title=None):
    """Kick off a Devin session. Returns at least {session_id, url}."""
    if config.DEVIN_MOCK:
        return _mock_create()

    payload = {"prompt": prompt}
    if structured_output_schema:
        payload["structured_output_schema"] = structured_output_schema
        if _api_version() == "v3":
            payload["structured_output_required"] = True
    if tags:
        payload["tags"] = tags
    if title:
        payload["title"] = title
    if config.MAX_ACU_LIMIT:
        payload["max_acu_limit"] = config.MAX_ACU_LIMIT

    if _api_version() == "v1":
        payload["idempotent"] = True

    url = f"{_v3_org_base()}/sessions" if _api_version() == "v3" else f"{config.DEVIN_API_BASE}/v1/sessions"
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(url, json=payload, headers=_headers())
        r.raise_for_status()
        return r.json()


async def get_session(session_id):
    """Fetch session status/output. Key fields: status/status_detail, pull_requests, structured_output."""
    if config.DEVIN_MOCK or session_id.startswith("mock-"):
        return _mock_get(session_id)

    url = (
        f"{_v3_org_base()}/sessions/{session_id}"
        if _api_version() == "v3"
        else f"{config.DEVIN_API_BASE}/v1/sessions/{session_id}"
    )
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(url, headers=_headers())
        r.raise_for_status()
        return r.json()


# --- mock implementation ---------------------------------------------------
def _mock_create():
    global _mock_counter
    _mock_counter += 1
    sid = f"mock-{_mock_counter}"
    _MOCK_REGISTRY[sid] = time.monotonic()
    return {
        "session_id": sid,
        "url": f"https://app.devin.ai/sessions/{sid}",
        "is_new_session": True,
    }


def _mock_get(session_id):
    started = _MOCK_REGISTRY.setdefault(session_id, time.monotonic())
    elapsed = time.monotonic() - started
    if elapsed < _MOCK_DURATION_SECONDS:
        return {
            "session_id": session_id,
            "status": "Devin is working on the fix",
            "status_enum": "working",
        }
    pr_num = abs(hash(session_id)) % 900 + 100
    pr_url = f"https://github.com/your-org/superset/pull/{pr_num}"
    return {
        "session_id": session_id,
        "status": "finished",
        "status_enum": "finished",
        "pull_request": {"url": pr_url},
        "structured_output": {
            "remediated": True,
            "summary": "Upgraded the vulnerable dependency, regenerated the lockfile, CI green.",
            "root_cause": "Transitive dependency pinned to a version with a known CVE.",
            "files_changed": ["requirements/base.txt", "setup.py"],
            "pr_url": pr_url,
            "tests_run": True,
            "confidence": 0.9,
        },
    }
