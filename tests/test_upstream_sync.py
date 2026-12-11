"""Exercise sync against real Git histories and a disposable GitHub API substitute."""

import subprocess

import pytest

from scripts import sync_upstream as sync


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def commit(path, content, message):
    path.write_text(content, encoding="utf-8")
    git("add", str(path))
    git("commit", "-m", message)
    return git("rev-parse", "HEAD")


class GitHub:
    def __init__(self):
        self.prs = []
        self.issues = []
        self.labels = []

    def __call__(self, method, route, data=None, *, paginate=False):
        if method == "GET":
            if route.startswith("issues?"):
                return [issue for issue in self.issues if issue["state"] == "open"]
            if route.startswith("pulls?"):
                return self.prs
            if route.startswith("labels?"):
                return self.labels
        if method == "POST":
            if route == "labels":
                self.labels.append(data)
                return data
            if route == "pulls":
                assert data["draft"] is True
                pr = {
                    "head": {"ref": data["head"], "repo": {"full_name": sync.REPO}},
                    "base": {"ref": data["base"]}, "state": "open", "html_url": "https://example.test/pr/1",
                }
                self.prs.append(pr)
                return pr
            if route == "issues":
                issue = {**data, "number": 1, "state": "open", "html_url": "https://example.test/issue/1"}
                self.issues.append(issue)
                return issue
        if (method, route) == ("PATCH", "issues/1"):
            self.issues[0].update(data)
            return self.issues[0]
        raise AssertionError((method, route))


@pytest.fixture
def repository(tmp_path, monkeypatch):
    path = tmp_path / "work"
    path.mkdir()
    monkeypatch.chdir(path)
    git("init", "-b", "main")
    git("config", "user.name", "Sellbird Test")
    git("config", "user.email", "test@example.test")
    git("init", "--bare", str(tmp_path / "origin.git"))
    git("remote", "add", "origin", str(tmp_path / "origin.git"))
    shared = path / "shared.txt"
    base = commit(shared, "ancestor\n", "Common ancestor")
    windows = commit(shared, "windows\n", "Windows main")
    git("push", "origin", "main")
    github = GitHub()
    monkeypatch.setattr(sync, "api", github)
    return path, base, windows, github


def run(windows, upstream, run_id=1):
    sync.sync(windows, upstream, write=True, run_url=f"https://example.test/run/{run_id}")


def test_preview_draft_retry_and_human_commit_are_preserved(repository):
    path, base, windows, github = repository
    git("switch", "--detach", base)
    upstream = commit(path / "upstream.txt", "upstream\n", "Official version")
    # A new hosted runner has no identity configured, even for merge --no-commit.
    git("config", "user.useConfigOnly", "true")
    git("config", "--unset", "user.name")
    git("config", "--unset", "user.email")
    sync.sync(windows, upstream, write=False, run_url="https://example.test/preview")
    assert not github.prs
    assert not git("ls-remote", "origin", f"refs/heads/{sync.BRANCH_PREFIX}{upstream}")

    run(windows, upstream)
    branch = f"{sync.BRANCH_PREFIX}{upstream}"
    git("fetch", "origin", f"refs/heads/{branch}")
    original = git("rev-parse", "FETCH_HEAD")
    assert git("show", "-s", "--format=%P", original).split() == [windows, upstream]
    # Recover a completed push interrupted before opening a PR.
    github.prs.clear()
    run(windows, upstream, run_id=2)
    assert len(github.prs) == 1

    git("config", "user.name", "Sellbird Test")
    git("config", "user.email", "test@example.test")
    git("switch", "--detach", original)
    edited = commit(path / "upstream.txt", "human correction\n", "Review correction")
    git("push", "origin", f"{edited}:refs/heads/{branch}")
    run(windows, upstream, run_id=3)
    assert len(github.prs) == 1
    assert git("ls-remote", "origin", f"refs/heads/{branch}").split()[0] == edited

    git("switch", "--detach", upstream)
    next_upstream = commit(path / "upstream.txt", "new official version\n", "Next official version")
    run(windows, next_upstream, run_id=4)
    assert len(github.prs) == 1
    assert not git("ls-remote", "origin", f"refs/heads/{sync.BRANCH_PREFIX}{next_upstream}")


def test_conflict_is_updated_once_and_closed_after_merge(repository):
    path, base, windows, github = repository
    git("switch", "--detach", base)
    upstream = commit(path / "shared.txt", "upstream\n", "Official conflicting edit")
    run(windows, upstream)
    run(windows, upstream, run_id=2)
    assert not github.prs
    assert len(github.issues) == 1
    assert len(github.labels) == 1
    assert "shared.txt" in github.issues[0]["body"]
    assert "https://example.test/run/2" in github.issues[0]["body"]
    assert not git("status", "--porcelain")

    git("switch", "--detach", windows)
    git("merge", "-s", "ours", "--no-ff", "-m", "Reviewed resolution", upstream)
    run(git("rev-parse", "HEAD"), upstream, run_id=3)
    assert github.issues[0]["state"] == "closed"
    assert not github.prs
