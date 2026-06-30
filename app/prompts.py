"""The Devin prompt + structured-output schema.

This is where Devin is used "as a core primitive": a precise remediation brief
plus a machine-readable contract for what it must report back. The structured
output is what makes the dashboard auditable instead of a black box.
"""
from . import config

# JSON Schema (Draft 7) Devin must satisfy when reporting its result.
REMEDIATION_SCHEMA = {
    "type": "object",
    "properties": {
        "remediated": {
            "type": "boolean",
            "description": "True only if a fix was implemented AND a PR was opened.",
        },
        "summary": {"type": "string", "description": "One-paragraph summary of the change."},
        "root_cause": {"type": "string"},
        "files_changed": {"type": "array", "items": {"type": "string"}},
        "pr_url": {"type": "string"},
        "tests_run": {"type": "boolean"},
        "confidence": {"type": "number", "description": "0-1 confidence the fix is correct."},
    },
    "required": ["remediated", "summary"],
}


def build_prompt(issue_number, issue_title, issue_body, issue_url):
    repo = config.GITHUB_REPO or "the connected repository"
    return f"""You are an autonomous engineer remediating a tracked issue in `{repo}`.

GitHub issue #{issue_number}: {issue_title}
{issue_url}

--- Issue details ---
{issue_body}
---------------------

Steps:
1. Reproduce / locate the problem in the codebase.
2. Implement the smallest correct fix — keep the diff tightly scoped to this issue.
3. Make sure the existing test suite and linters still pass.
4. Open a pull request against `{repo}`. Put "Closes #{issue_number}" in the PR body.
5. Fill in the structured output with what you changed and the PR URL.

Do not refactor unrelated code or expand scope beyond this single issue."""
