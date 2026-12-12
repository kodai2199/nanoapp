"""One GitHub issue per failing CI job, opened or updated by a failed master or nightly run.

python scripts/ci_issue.py        (in the last job of ci.yml and full.yml, on failure)

Reads NEEDS_JSON (`toJSON(needs)`), GH_TOKEN, GITHUB_REPOSITORY, GITHUB_RUN_ID and GITHUB_SERVER_URL. For each
job whose result is "failure" it looks for an open issue titled `CI failed: <job>`: found, it gets a comment with
the run's link; not found, one is opened. Standard library only; talks to GitHub through the `gh` CLI.
"""

import json
import os
import subprocess
import sys

TITLE = "CI failed: {job}"


def failed_jobs(needs: dict[str, dict]) -> list[str]:
    return sorted(job for job, info in needs.items() if info.get("result") == "failure")


def gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=True
    ).stdout


def find_open(title: str) -> str | None:
    found = json.loads(
        gh(
            "issue",
            "list",
            "--state",
            "open",
            "--search",
            f'"{title}" in:title',
            "--json",
            "number,title",
        )
    )
    for issue in found:
        if issue["title"] == title:
            return str(issue["number"])
    return None


def failing_legs(run_id: str) -> list[str]:
    """Names of the jobs of this run that failed (a matrix leg is a job); best effort."""
    try:
        text = gh(
            "api",
            f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}/jobs",
            "--paginate",
            "--jq",
            '.jobs[] | select(.conclusion == "failure") | .name',
        )
    except (subprocess.CalledProcessError, KeyError):
        return []
    return text.splitlines()


def main() -> int:
    needs = json.loads(os.environ["NEEDS_JSON"])
    run_id = os.environ["GITHUB_RUN_ID"]
    url = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}"
    legs = failing_legs(run_id)
    body = f"The {os.environ.get('GITHUB_EVENT_NAME', '')} run on {os.environ.get('GITHUB_REF_NAME', '')} failed: {url}"
    if legs:
        body += "\n\nFailed jobs:\n" + "\n".join(f"- {leg}" for leg in legs)
    for job in failed_jobs(needs):
        title = TITLE.format(job=job)
        number = find_open(title)
        if number:
            gh("issue", "comment", number, "--body", body)
            print(f"commented on #{number}: {title}")
        else:
            print(gh("issue", "create", "--title", title, "--body", body).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
