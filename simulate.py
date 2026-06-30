"""Fire a synthetic GitHub `issues` webhook at the local orchestrator.

Lets reviewers (or you, offline) exercise the whole pipeline with no GitHub
config. Pair with DEVIN_MOCK=true and the dashboard lights up end to end.

    python simulate.py        # one issue
    python simulate.py 5      # five issues
"""
import json
import sys

import httpx

ORCH = "http://localhost:8000/webhook/github"

SAMPLE = {
    "action": "opened",
    "issue": {
        "number": 9001,
        "title": "Upgrade vulnerable transitive dependency flagged by scan",
        "html_url": "https://github.com/your-org/superset/issues/9001",
        "labels": [{"name": "devin-auto"}, {"name": "security"}],
        "body": "A dependency has a known CVE. Upgrade to a patched version and ensure tests pass.",
    },
}


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    with httpx.Client(timeout=30) as client:
        for i in range(n):
            payload = json.loads(json.dumps(SAMPLE))  # deep copy
            payload["issue"]["number"] = 9001 + i
            payload["issue"]["title"] = f"[sim] Remediate finding #{i + 1}"
            payload["issue"]["html_url"] = f"https://github.com/your-org/superset/issues/{9001 + i}"
            r = client.post(ORCH, headers={"X-GitHub-Event": "issues"}, json=payload)
            print(r.status_code, r.json())


if __name__ == "__main__":
    main()
