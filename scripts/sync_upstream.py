"""Read-only upstream review. No checkout, write token, issue or PR required."""

import argparse
import json
import re
import subprocess

UPSTREAM = "ethanplusai/sellbird"
# Last reviewed upstream revision, independent of the Windows build ancestry.
REVIEWED = "b9787e43dd06f75fb000b42aab8cd611fd93abb4"


def sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a full commit SHA")
    return value


def read_api(path):
    result = subprocess.run(
        ["gh", "api", "--method", "GET", f"repos/{UPSTREAM}/{path}"],
        check=True, capture_output=True, encoding="utf-8", timeout=45,
    )
    return json.loads(result.stdout)


def report(base, read=read_api):
    base = sha(base)
    head = sha(read("commits/main")["sha"])
    commits = {}
    page = 1
    while base != head:
        data = read(f"compare/{base}...{head}?per_page=100&page={page}")
        if data["status"] != "ahead" or data["behind_by"] != 0:
            raise ValueError("Upstream history changed. Review the baseline manually.")
        count = len(commits)
        for item in data["commits"]:
            title = item["commit"]["message"].split("\n", 1)[0]
            commits[sha(item["sha"])] = " ".join(title.split())[:240]
        if len(commits) == data["ahead_by"] and head in commits:
            break
        if len(commits) <= count or len(commits) >= data["ahead_by"]:
            raise ValueError("Incomplete upstream comparison")
        page += 1
    return {"base": base, "head": head, "changes": [
        {"sha": key, "title": title, "url": f"https://github.com/{UPSTREAM}/commit/{key}"}
        for key, title in commits.items()
    ]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", default=REVIEWED, type=sha)
    print(json.dumps(report(parser.parse_args().since), ensure_ascii=True, indent=2))
