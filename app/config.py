"""Central configuration, read from the environment (with .env support).

Everything the orchestrator needs to talk to Devin + GitHub lives here so the
rest of the code never touches os.environ directly.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # read a local .env if present (no-op in Docker where env_file is used)


def _get(name, default=None):
    return os.environ.get(name, default)


def _bool(name, default="false"):
    return _get(name, default).lower() in ("1", "true", "yes", "on")


# --- Devin API -------------------------------------------------------------
DEVIN_API_BASE = _get("DEVIN_API_BASE", "https://api.devin.ai")
DEVIN_API_KEY = _get("DEVIN_API_KEY", "")
DEVIN_ORG_ID = _get("DEVIN_ORG_ID", "")
DEVIN_API_VERSION = _get("DEVIN_API_VERSION", "auto").lower()
# When true, the Devin client is fully simulated: the whole pipeline (webhook ->
# session -> poller -> PR -> dashboard) works end to end with NO API key or ACUs.
# This is what powers `make simulate` and the reproducible demo for reviewers.
DEVIN_MOCK = _bool("DEVIN_MOCK")
MAX_ACU_LIMIT = int(_get("MAX_ACU_LIMIT", "10"))  # cost ceiling per remediation

# --- GitHub fork -----------------------------------------------------------
GITHUB_TOKEN = _get("GITHUB_TOKEN", "")
GITHUB_REPO = _get("GITHUB_REPO", "")  # "owner/repo" of your Superset fork
TARGET_LABEL = _get("TARGET_LABEL", "devin-auto")  # only act on issues with this label

# --- Webhook / poller ------------------------------------------------------
# Leave WEBHOOK_SECRET blank to skip signature verification (handy for `simulate`).
WEBHOOK_SECRET = _get("WEBHOOK_SECRET", "")
POLL_INTERVAL_SECONDS = int(_get("POLL_INTERVAL_SECONDS", "20"))

# --- Storage ---------------------------------------------------------------
DB_PATH = _get("DB_PATH", "data/orchestrator.db")
