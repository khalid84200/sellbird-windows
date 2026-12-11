"""Synchronize the public Windows fork without merging a pull request."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path


REPO = "khalid84200/sellbird-windows"
UPSTREAM = "https://github.com/ethanplusai/sellbird.git"
BRANCH_PREFIX = "codex/upstream-sync/"
CONFLICT_LABEL = "upstream-sync-conflict"
ISSUE_MARKER = "<!-- sellbird-upstream-conflict -->"
SHA = re.compile(r"[0-9a-f]{40}")
GIT_IDENTITY = (
    "-c", "user.name=github-actions[bot]",
    "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
)


def git(*args: str, check: bool = True):
    return subprocess.run(
        ["git", *args], check=check, text=True, encoding="utf-8",
        stdout=subprocess.PIPE,
    )


def api(method: str, route: str, data=None, *, paginate: bool = False):
    args = ["gh", "api", "--method", method, f"repos/{REPO}/{route}"]
    if paginate:
        args += ["--paginate", "--slurp"]
    if data is not None:
        args += ["--input", "-"]
    result = subprocess.run(
        args, input=json.dumps(data) if data is not None else None,
        check=True, text=True, encoding="utf-8", stdout=subprocess.PIPE,
    )
    result = json.loads(result.stdout)
    return [item for page in result for item in page] if paginate else result


def ancestor(commit: str, descendant: str) -> bool:
    code = git("merge-base", "--is-ancestor", commit, descendant, check=False).returncode
    if code not in (0, 1):
        raise RuntimeError(f"Cannot compare {commit} and {descendant}")
    return code == 0


def sha(ref: str) -> str:
    commit = git("rev-parse", "--verify", ref).stdout.strip()
    if not SHA.fullmatch(commit):
        raise RuntimeError(f"Invalid commit for {ref}")
    return commit


def markdown_block(text: str) -> str:
    return "    " + text.rstrip().replace("\n", "\n    ") + "\n"


def summary(text: str) -> None:
    print(text, flush=True)
    if name := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(name).open("a", encoding="utf-8") as report:
            report.write(text + "\n\n")


def managed_conflict():
    issues = api("GET", f"issues?state=open&labels={CONFLICT_LABEL}&per_page=100", paginate=True)
    ours = [issue for issue in issues if ISSUE_MARKER in (issue["body"] or "") and "pull_request" not in issue]
    if len(ours) > 1:
        raise RuntimeError("Several open managed conflict issues exist.")
    return ours[0] if ours else None


def close_resolved_conflict(windows: str) -> None:
    issue = managed_conflict()
    if issue is None:
        return
    tracked = re.search(r"<!-- sellbird-upstream: ([0-9a-f]{40}) -->", issue["body"])
    if tracked and ancestor(tracked[1], windows):
        api("PATCH", f"issues/{issue['number']}", {"state": "closed", "state_reason": "completed"})
        summary(f"Conflict tracking closed after integration: {issue['html_url']}")


def record_conflict(windows: str, upstream: str, conflicts: list[str], run_url: str) -> None:
    issue = managed_conflict()
    if issue is None:
        labels = api("GET", "labels?per_page=100", paginate=True)
        if not any(label["name"] == CONFLICT_LABEL for label in labels):
            api("POST", "labels", {
                "name": CONFLICT_LABEL, "color": "d93f0b",
                "description": "Official Sellbird merge requires manual conflict resolution",
            })
    body = (
        f"{ISSUE_MARKER}\n<!-- sellbird-upstream: {upstream} -->\n"
        f"Windows main: `{windows}`\n\nOfficial Sellbird main: `{upstream}`\n\n"
        "Files with merge conflicts:\n\n"
        + markdown_block("\n".join(conflicts))
        + f"\n[GitHub Actions report]({run_url})\n"
    )
    payload = {"title": "Sellbird upstream synchronization conflict", "body": body}
    if issue:
        result = api("PATCH", f"issues/{issue['number']}", payload)
    else:
        result = api("POST", "issues", {**payload, "labels": [CONFLICT_LABEL]})
    summary(f"Conflict tracking: {result['html_url']}")


def merge_candidate(windows: str, upstream: str) -> list[str]:
    git("switch", "--detach", windows)
    merge = git(*GIT_IDENTITY, "merge", "--no-ff", "--no-commit", upstream, check=False)
    if merge.stdout:
        print(merge.stdout, flush=True)
    if merge.returncode == 0:
        return []
    conflicts = git("diff", "--name-only", "--diff-filter=U", "-z").stdout.rstrip("\0")
    if not conflicts:
        raise RuntimeError("Git merge failed without reporting conflicted paths.")
    git("merge", "--abort")
    return sorted(conflicts.split("\0"))


def sync(windows: str, upstream: str, *, write: bool, run_url: str) -> None:
    summary(f"Windows main: `{windows}`  \nOfficial Sellbird main: `{upstream}`")
    if write:
        close_resolved_conflict(windows)
    if ancestor(upstream, windows):
        summary("The official commit is already included. No branch or pull request is needed.")
        return

    branch = BRANCH_PREFIX + upstream
    prs = api("GET", "pulls?state=all&per_page=100", paginate=True)
    for pr in prs:
        head = pr["head"]
        repo = head["repo"]
        if pr["base"]["ref"] != "main" or not repo or repo["full_name"] != REPO:
            continue
        if head["ref"] == branch:
            summary(f"This upstream commit already has a pull request ({pr['state']}): {pr['html_url']}")
            return
        if head["ref"].startswith(BRANCH_PREFIX) and pr["state"] == "open":
            summary(f"An earlier synchronization is still open: {pr['html_url']}")
            return

    commits = git("log", "--no-merges", "--format=%h %s", f"{windows}..{upstream}").stdout
    changed = git("diff", "--name-only", f"{windows}...{upstream}").stdout.splitlines()
    review = [path for path in changed if path.startswith((
        ".github/", "installer/", "sellbird/web/", "sellbird/integrations/",
        "sellbird/desktop/", "sellbird/dashboard.py", "sellbird/state.py",
    ))]
    conflicts = merge_candidate(windows, upstream)
    if conflicts:
        summary("Merge conflicts:\n\n" + markdown_block("\n".join(conflicts)))
        if write:
            record_conflict(windows, upstream, conflicts, run_url)
        return

    if not write:
        git("merge", "--abort")
        summary("The merge is clean. Preview completed.\n\n" + markdown_block(commits))
        return

    summary("Merge candidate verified.\n\n" + markdown_block(commits))
    existing = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}").stdout.split()
    if existing:
        git("fetch", "--no-tags", "origin", f"refs/heads/{branch}")
        candidate = sha("FETCH_HEAD")
        parents = git("show", "-s", "--format=%P", candidate).stdout.split()
        if parents != [windows, upstream]:
            raise RuntimeError("A synchronization branch exists with a different base or upstream commit.")
        git("merge", "--abort")
    else:
        git(*GIT_IDENTITY, "commit", "-m", f"Merge official Sellbird {upstream[:12]}")
        candidate = sha("HEAD")
        if not ancestor(upstream, candidate):
            raise RuntimeError("The merge candidate lost the official commit.")
        git("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
            "push", "origin", f"{candidate}:refs/heads/{branch}")

    body = (
        f"Windows: `{windows}`\n\nOfficial Sellbird: `{upstream}`\n\n"
        "## Upstream commits\n\n" + markdown_block(commits)
        + "\n## Files requiring review\n\n"
        + (markdown_block("\n".join(review)) if review else "No maintained Windows or translation paths changed.\n")
        + "\n## Checks before merge\n\n"
        + "- Review Windows behavior and French/English messages in context.\n"
        + "- Require the test matrix for the latest pull request commit.\n"
        + "- Use a merge commit to preserve the upstream history.\n"
        + f"\n[GitHub Actions report]({run_url})\n"
    )
    pr = api("POST", "pulls", {
        "title": f"Synchronize official Sellbird {upstream[:12]}",
        "head": branch, "base": "main", "body": body, "draft": True,
    })
    summary(f"Draft pull request: {pr['html_url']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Run on main in the public Sellbird Windows repository.")
    git("fetch", "--no-tags", "origin", "refs/heads/main")
    windows = sha("FETCH_HEAD")
    git("fetch", "--no-tags", UPSTREAM, "refs/heads/main")
    upstream = sha("FETCH_HEAD")
    run_url = f"https://github.com/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    sync(windows, upstream, write=args.write, run_url=run_url)


if __name__ == "__main__":
    main()
