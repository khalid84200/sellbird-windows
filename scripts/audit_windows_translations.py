"""Report changed dashboard messages that need a French translation review."""

from __future__ import annotations

import argparse
import ast
from html.parser import HTMLParser
import re
import subprocess
from pathlib import Path


WEB = "sellbird/web/"
PYTHON_SURFACES = ("sellbird/dashboard.py", "sellbird/integrations/", "sellbird/sending_mode.py")
ATTRIBUTES = {"title", "placeholder", "aria-label", "alt"}
FIELDS = {"error", "fix", "label", "message", "reason", "title"}
QUOTED = r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
CATALOG_KEY = re.compile(r"^\s*" + QUOTED + r"\s*:", re.M)
JS_MESSAGE = re.compile(
    r"""(?:\.(?:textContent|innerText)\s*=\s*|\b(?:toast|alert|confirm)\(\s*"""
    r"""|\.setAttribute\(\s*['"](?:title|placeholder|aria-label|alt)['"]\s*,\s*)"""
    + QUOTED,
)
VARIABLE = re.compile(r"\$\{[^}]+\}|\{[A-Za-z_][^}]*\}|%\([^)]+\)[a-z]")
WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def git(*args: str, check: bool = True):
    return subprocess.run(
        ["git", *args], check=check, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def quote_value(raw: str) -> str:
    return raw[1:-1].replace(r"\'", "'").replace(r'\"', '"').replace(r"\n", " ")


def normalize(text: str) -> str:
    return " ".join(text.split())


class DashboardHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels: list[tuple[int, str]] = []
        self.ignored: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"code", "pre", "script", "style", "textarea"}:
            self.ignored.append(tag)
        if not self.ignored:
            for key, value in attrs:
                if key in ATTRIBUTES and value:
                    self.labels.append((self.getpos()[0], value))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.ignored and tag == self.ignored[-1]:
            self.ignored.pop()

    def handle_data(self, data):
        if not self.ignored:
            self.labels.append((self.getpos()[0], data))


def python_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for item in node.values:
            if isinstance(item, ast.FormattedValue):
                parts.append("{" + ast.unparse(item.value) + "}")
            else:
                parts.append(python_text(item))
        return "".join(parts)
    return ""


def python_labels(source: str):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if key and python_text(key) in FIELDS:
                    yield value.lineno, python_text(value)
        if isinstance(node, ast.keyword) and node.arg in FIELDS:
            yield node.lineno, python_text(node.value)


def labels(path: str, source: str) -> dict[str, int]:
    if path.startswith(WEB) and path.endswith(".html"):
        parser = DashboardHTML()
        parser.feed(source)
        entries = parser.labels
    elif path.startswith(WEB) and path.endswith(".js") and not Path(path).name.startswith("i18n"):
        entries = [
            (1 + source.count("\n", 0, match.start()), quote_value(match[1]))
            for match in JS_MESSAGE.finditer(source)
        ]
    elif path.endswith(".py") and path.startswith(PYTHON_SURFACES):
        entries = python_labels(source)
    else:
        return {}

    found = {}
    for line, value in entries:
        value = normalize(value)
        if value and WORD.search(value):
            found.setdefault(value, line)
    return found


def source_at(ref: str, path: str) -> str:
    result = git("show", f"{ref}:{path}", check=False)
    return result.stdout if result.returncode == 0 else ""


def catalog_at(ref: str) -> set[str]:
    catalogs = git("ls-tree", "-r", "--name-only", "-z", ref, "--", WEB).stdout.split("\0")
    return {
        normalize(quote_value(match[1]))
        for path in catalogs if Path(path).name.startswith("i18n") and path.endswith(".js")
        for match in CATALOG_KEY.finditer(source_at(ref, path))
    }


def audit(paths: list[str], base: str, head: str) -> str:
    catalog = catalog_at(head)
    missing, possibly_unused, changed = [], [], []
    for path in paths:
        old_source = source_at(base, path)
        new_source = source_at(head, path)
        old, new = labels(path, old_source), labels(path, new_source)
        if path.startswith(PYTHON_SURFACES) or (
            path.startswith(WEB) and path.endswith((".html", ".js"))
        ):
            changed.append(path)
        for value in sorted(new.keys() - old.keys() - catalog):
            variables = ", ".join(VARIABLE.findall(value))
            detail = f" (variables: {variables})" if variables else ""
            missing.append(f"{path}:{new[value]} — {value}{detail}")
        for value in sorted((old.keys() - new.keys()) & catalog):
            possibly_unused.append(f"{path}:{old[value]} — {value}")

    report = ["## French dashboard translation review"]
    if not changed:
        return "\n".join(report + ["", "No dashboard translation surface changed."])
    report += ["", "Changed surfaces to review (including dynamic messages):", ""]
    report += [f"    {path}" for path in changed]
    if missing:
        report += ["", "New messages without an exact catalog key:", ""]
        report += [f"    {item}" for item in missing]
    if possibly_unused:
        report += ["", "Check whether these removed messages still need their catalog entry:", ""]
        report += [f"    {item}" for item in possibly_unused]
    report += ["", "Review dynamic patterns and variables in context before merging."]
    return "\n".join(report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("head")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    paths = git("diff", "--name-only", "--no-renames", "-z", args.base, args.head,
                "--", WEB, *PYTHON_SURFACES).stdout.rstrip("\0")
    report = audit(paths.split("\0") if paths else [], args.base, args.head)
    if args.output:
        with args.output.open("a", encoding="utf-8") as sink:
            sink.write(report + "\n")
    print(report)


if __name__ == "__main__":
    main()
