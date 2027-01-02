import subprocess

import pytest

from scripts import sync_upstream as watch


def test_no_change():
    assert watch.report("a" * 40, lambda _: {"sha": "a" * 40})["changes"] == []


def test_pinned_comparison_and_read_only(monkeypatch):
    base, mid, head = (letter * 40 for letter in "abc")
    calls = []

    def get(args, **kwargs):
        import json
        assert args[:4] == ["gh", "api", "--method", "GET"]
        calls.append(args[4])
        if len(calls) == 1:
            data = {"sha": head}
        else:
            key = mid if len(calls) == 2 else head
            data = {"status": "ahead", "ahead_by": 2, "behind_by": 0,
                    "commits": [{"sha": key, "commit": {"message": "Title\nDetails"}}]}
        return subprocess.CompletedProcess(args, 0, json.dumps(data))

    monkeypatch.setattr(subprocess, "run", get)
    changes = watch.report(base)["changes"]
    assert [c["sha"] for c in changes] == [mid, head]
    assert changes[0]["title"] == "Title"
    assert calls[-1].endswith(f"compare/{base}...{head}?per_page=100&page=2")


@pytest.mark.parametrize("status", ["diverged", "behind", "ahead"])
def test_incomplete_or_diverged_comparison_is_not_a_clean_report(status):
    def get(path):
        if path == "commits/main":
            return {"sha": "c" * 40}
        return {"status": status, "behind_by": 0, "ahead_by": 2, "commits": []}
    with pytest.raises(ValueError):
        watch.report("a" * 40, get)


def test_invalid_baseline():
    with pytest.raises(ValueError):
        watch.report("main")
