"""Seed the planted findings into your Superset fork as GitHub issues.

This script IS the "event source" in the demo: a scanner/triage step that turns
findings into tickets. The labels in `findings.json` represent the policy output:
well-scoped CVEs and scanner findings get `devin-auto`, vague findings get
`needs-human-review`.
Run once after `gh repo fork`:

    python seed_issues.py
"""
import json
import sys
from urllib.parse import quote

import httpx

from app import config

API = "https://api.github.com"
LABEL_COLORS = {
    "devin-auto": "5319e7",
    "security": "d73a4a",
    "static-analysis": "fbca04",
    "code-quality": "0e8a16",
    "dependencies": "0366d6",
    "policy:auto-approved": "0e8a16",
    "needs-human-review": "d93f0b",
}


def ensure_label(client, headers, name):
    encoded = quote(name, safe="")
    url = f"{API}/repos/{config.GITHUB_REPO}/labels/{encoded}"
    r = client.get(url, headers=headers)
    if r.status_code == 200:
        return
    if r.status_code != 404:
        print(f"  ! could not check label {name}: {r.status_code} {r.text[:120]}")
        return

    payload = {
        "name": name,
        "color": LABEL_COLORS.get(name, "ededed"),
        "description": "Used by the Devin remediation orchestrator.",
    }
    r = client.post(f"{API}/repos/{config.GITHUB_REPO}/labels", json=payload, headers=headers)
    if r.status_code in (201, 422):  # 422 can happen if the label was created concurrently.
        print(f"  ✓ label ready: {name}")
    else:
        print(f"  ! could not create label {name}: {r.status_code} {r.text[:120]}")


def main():
    if not config.GITHUB_TOKEN or not config.GITHUB_REPO:
        sys.exit("Set GITHUB_TOKEN and GITHUB_REPO=owner/repo in your .env first.")

    with open("findings.json") as f:
        findings = json.load(f)

    headers = {
        "Authorization": f"Bearer {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    print(f"Seeding {len(findings)} issue(s) into {config.GITHUB_REPO} …")
    with httpx.Client(timeout=30) as client:
        labels_to_create = set()
        for f in findings:
            labels_to_create.update(f.get("labels", []))
        for label in sorted(labels_to_create):
            ensure_label(client, headers, label)

        for f in findings:
            labels = list(dict.fromkeys(f.get("labels", [])))
            payload = {"title": f["title"], "body": f["body"], "labels": labels}
            r = client.post(
                f"{API}/repos/{config.GITHUB_REPO}/issues", json=payload, headers=headers
            )
            if r.status_code >= 300:
                print(f"  ✗ {f['title']}: {r.status_code} {r.text[:160]}")
                continue
            d = r.json()
            print(f"  ✓ #{d['number']} {d['title']} -> {d['html_url']}")


if __name__ == "__main__":
    main()
