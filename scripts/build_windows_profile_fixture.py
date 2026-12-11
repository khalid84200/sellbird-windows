"""Seed and check a disposable profile using the schema created by Sellbird 0.5.7."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import yaml

from sellbird.sqlite_migrations import LEGACY_WINDOWS_VERSION, WINDOWS_SCHEMA_VERSION
from sellbird.state import MIGRATIONS


DRAFT_ID = "windows-setup-draft"
SUBJECT = "Échange au sujet de votre atelier"
BODY = "Bonjour,\nPouvons-nous échanger au sujet de votre atelier ?\nMerci."
DATE = "2026-01-15"
GEMINI_CALLS = 23
RULES_PATH = Path("skills/email_rules.md")
RULES = "Rédigez les e-mails en français et vouvoyez le destinataire.\n"


def check_database(path: Path, *, version: int, migrated: bool = False) -> None:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        expected = {
            "PRAGMA integrity_check": ("ok",),
            "PRAGMA user_version": (version,),
            f"SELECT subject, body, status FROM outbox WHERE id = '{DRAFT_ID}'": (
                SUBJECT, BODY, "pending_review",
            ),
            f"SELECT antigravity_calls FROM usage_log WHERE date = '{DATE}'": (GEMINI_CALLS,),
        }
        if migrated:
            expected["SELECT version FROM sellbird_windows_schema"] = (WINDOWS_SCHEMA_VERSION,)
        for query, values in expected.items():
            if db.execute(query).fetchone() != values:
                raise RuntimeError(f"Unexpected profile data for {query} in {path.name}")


def seed(profile: Path) -> None:
    with closing(sqlite3.connect((profile / "data/sellbird.db").as_uri() + "?mode=rw", uri=True)) as db, db:
        if db.execute("PRAGMA user_version").fetchone() != (LEGACY_WINDOWS_VERSION,):
            raise RuntimeError("The baseline executable did not create the 0.5.7 schema")
        db.execute(
            "INSERT INTO outbox (id, to_email, subject, body) VALUES (?, ?, ?, ?)",
            (DRAFT_ID, "windows-recipe@example.test", SUBJECT, BODY),
        )
        db.execute(
            "INSERT INTO usage_log (id, date, antigravity_calls) VALUES (?, ?, ?)",
            ("windows-setup-gemini", DATE, GEMINI_CALLS),
        )
    config_file = profile / "sellbird.yaml"
    config = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    config.setdefault("writer", {})["email_rules"] = RULES_PATH.as_posix()
    config_file.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    rules = profile / RULES_PATH
    rules.parent.mkdir(exist_ok=True)
    rules.write_text(RULES, encoding="utf-8")


def verify(profile: Path) -> None:
    database = profile / "data/sellbird.db"
    check_database(database, version=len(MIGRATIONS), migrated=True)
    backups = list(database.parent.glob("sellbird.db.pre-migration-*.bak"))
    if len(backups) != 1:
        raise RuntimeError(f"Expected one pre-migration backup, found {len(backups)}")
    check_database(backups[0], version=LEGACY_WINDOWS_VERSION)
    config = yaml.safe_load((profile / "sellbird.yaml").read_text(encoding="utf-8"))
    if config["writer"]["email_rules"] != RULES_PATH.as_posix():
        raise RuntimeError("Upgrade changed the configured email rules path")
    if (profile / RULES_PATH).read_text(encoding="utf-8") != RULES:
        raise RuntimeError("Upgrade changed the email rules")


if __name__ == "__main__":
    action, path = sys.argv[1:]
    profile = Path(path).resolve()
    if action == "codex-login":
        from sellbird.codex_windows import prepare_login_directory

        directory = profile / "data/codex-login"
        prepare_login_directory(directory)
        (directory / "auth.json").write_text('{"fixture": true}', encoding="utf-8")
    elif action == "seed":
        seed(profile)
        check_database(profile / "data/sellbird.db", version=LEGACY_WINDOWS_VERSION)
    elif action == "verify":
        verify(profile)
    else:
        raise ValueError(f"Unknown profile fixture action: {action}")
