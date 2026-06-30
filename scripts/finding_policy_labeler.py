"""Apply a simple auto-remediation policy to security findings.

This is intentionally small enough to explain in a demo: dependency CVEs and
static-analysis findings get `devin-auto` only when they contain enough
structured context for Devin to make a scoped engineering change. Vague findings
get `needs-human-review`.
"""
import json
import os
import re
import sys
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import Request, urlopen


AUTO_LABEL = "devin-auto"
APPROVED_LABEL = "policy:auto-approved"
REVIEW_LABEL = "needs-human-review"
SOURCE_LABELS = {"dependencies", "security", "static-analysis", "code-quality"}

LABELS = {
    AUTO_LABEL: ("5319e7", "Approved for the Devin remediation orchestrator."),
    APPROVED_LABEL: ("0e8a16", "Policy approved for autonomous remediation."),
    REVIEW_LABEL: ("d93f0b", "Needs human review before autonomous remediation."),
}


def _event_issue():
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not event_path:
        sys.exit("GITHUB_EVENT_PATH is not set")
    with open(event_path, encoding="utf-8") as f:
        event = json.load(f)
    issue = event.get("issue")
    if not issue:
        sys.exit("No issue payload found")
    return issue


def _request(method, path, token, payload=None):
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(
        f"{api}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urlopen(req) as response:
        if response.status == 204:
            return None
        return json.loads(response.read() or b"{}")


def _ensure_label(repo, token, name):
    color, description = LABELS[name]
    encoded = quote(name, safe="")
    try:
        _request("GET", f"/repos/{repo}/labels/{encoded}", token)
    except HTTPError as e:
        if e.code != 404:
            raise
        _request(
            "POST",
            f"/repos/{repo}/labels",
            token,
            {"name": name, "color": color, "description": description},
        )


def _add_labels(repo, issue_number, token, labels):
    for label in labels:
        _ensure_label(repo, token, label)
    _request(
        "POST",
        f"/repos/{repo}/issues/{issue_number}/labels",
        token,
        {"labels": labels},
    )


def _missing(checks):
    return [name for name, ok in checks.items() if not ok]


def eligible(issue):
    labels = {label["name"] for label in issue.get("labels", [])}
    text = f"{issue.get('title', '')}\n{issue.get('body', '') or ''}"
    lower_text = text.lower()

    if not labels.intersection(SOURCE_LABELS):
        return False, "not a security or quality finding"

    dependency_checks = {
        "CVE id": bool(re.search(r"\bCVE-\d{4}-\d+\b", text)),
        "package": "package:" in lower_text,
        "severity": "severity:" in lower_text,
        "patched version": "patched:" in lower_text or "fixed:" in lower_text,
    }
    scanner_checks = {
        "scanner": "scanner:" in lower_text,
        "rule id": "rule:" in lower_text or "rule id:" in lower_text,
        "severity": "severity:" in lower_text,
        "file/path": "file:" in lower_text or "path:" in lower_text,
        "remediation guidance": (
            "remediation:" in lower_text
            or "recommendation:" in lower_text
            or "fix:" in lower_text
        ),
    }

    if not _missing(dependency_checks):
        return True, "well-scoped dependency CVE"
    if not _missing(scanner_checks):
        return True, "well-scoped scanner finding"

    if "scanner:" in lower_text or "static-analysis" in labels:
        return False, "missing scanner fields: " + ", ".join(_missing(scanner_checks))
    return False, "missing dependency fields: " + ", ".join(_missing(dependency_checks))


def main():
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        sys.exit("GITHUB_TOKEN and GITHUB_REPOSITORY are required")

    issue = _event_issue()
    issue_number = issue["number"]
    labels = {label["name"] for label in issue.get("labels", [])}

    if AUTO_LABEL in labels:
        print(f"#{issue_number}: already has {AUTO_LABEL}; leaving it alone")
        return
    if REVIEW_LABEL in labels:
        print(f"#{issue_number}: already has {REVIEW_LABEL}; leaving it alone")
        return

    ok, reason = eligible(issue)
    if ok:
        print(f"#{issue_number}: approved - {reason}")
        _add_labels(repo, issue_number, token, [AUTO_LABEL, APPROVED_LABEL])
    else:
        print(f"#{issue_number}: needs review - {reason}")
        if labels.intersection(SOURCE_LABELS):
            _add_labels(repo, issue_number, token, [REVIEW_LABEL])


if __name__ == "__main__":
    main()
