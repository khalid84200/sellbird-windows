"""SQLite schema upgrades for a Windows profile and its upstream counterpart."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Sequence

import aiosqlite

from sellbird.storage import BUSY_TIMEOUT_SECONDS


LAST_UPSTREAM_BEFORE_LEGACY_WINDOWS = 23
LEGACY_WINDOWS_VERSION = 24
WINDOWS_SCHEMA_VERSION = 1
WINDOWS_USAGE_COLUMN = "ALTER TABLE usage_log ADD COLUMN antigravity_calls INTEGER DEFAULT 0;"
_SCHEMA_QUERY = """
    SELECT type, name, tbl_name, sql FROM sqlite_schema
    WHERE name NOT GLOB 'sqlite_*' ORDER BY type, name
"""
# Preserve whitespace inside SQLite literals and quoted identifiers.
_SQL_TOKENS = re.compile(
    r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|`(?:[^`]|``)*`|\[[^]]*\]|\w+|\S"""
)


def _schema_signature(rows):
    return [(kind, name, table, _SQL_TOKENS.findall(sql or "")) for kind, name, table, sql in rows]


def _expected_schema(migrations: Sequence[str], *, legacy_windows: bool = False):
    with closing(sqlite3.connect(":memory:")) as db:
        for script in migrations:
            db.executescript(script)
        if legacy_windows:
            db.executescript(WINDOWS_USAGE_COLUMN)
        return _schema_signature(db.execute(_SCHEMA_QUERY))


async def _read_versions(db: aiosqlite.Connection) -> tuple[int, int | None]:
    [(upstream_version,)] = await db.execute_fetchall("PRAGMA user_version")
    marker = await db.execute_fetchall(
        "SELECT name FROM sqlite_schema WHERE type = 'table' AND name = 'sellbird_windows_schema'"
    )
    if not marker:
        return upstream_version, None
    versions = await db.execute_fetchall("SELECT version FROM sellbird_windows_schema")
    if list(versions) != [(WINDOWS_SCHEMA_VERSION,)]:
        raise RuntimeError(
            "Unsupported Sellbird Windows SQLite schema version. "
            "Open this profile with a compatible version."
        )
    return upstream_version, WINDOWS_SCHEMA_VERSION


async def _backup_before_upgrade(path: Path) -> None:
    """Make and verify a standalone SQLite snapshot while the writer lock is held."""
    fd, name = tempfile.mkstemp(prefix=f"{path.name}.pre-migration-", suffix=".tmp", dir=path.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        source_uri = f"{path.resolve().as_uri()}?mode=ro"
        # A separate reader sees the committed database, including rows in the WAL.
        async with aiosqlite.connect(temporary) as backup:
            async with aiosqlite.connect(source_uri, uri=True, timeout=BUSY_TIMEOUT_SECONDS) as source:
                await source.backup(backup)
        backup_uri = f"{temporary.resolve().as_uri()}?mode=ro"
        async with aiosqlite.connect(backup_uri, uri=True) as backup:
            if list(await backup.execute_fetchall("PRAGMA quick_check")) != [("ok",)]:
                raise RuntimeError("Sellbird SQLite backup failed its integrity check. The profile was left unchanged.")
        temporary.rename(temporary.with_suffix(".bak"))
    finally:
        temporary.unlink(missing_ok=True)


async def _execute_script_in_transaction(db: aiosqlite.Connection, script: str) -> None:
    # sqlite3.executescript commits a pending transaction in legacy transaction mode.
    # SQLite's parser accounts for semicolons in comments, literals and triggers.
    start = 0
    for index, char in enumerate(script):
        if char == ";" and sqlite3.complete_statement(script[start:index + 1]):
            await db.execute(script[start:index + 1])
            start = index + 1
    if script[start:].strip():
        await db.execute(script[start:])


async def migrate_sqlite(db: aiosqlite.Connection, db_path: str, migrations: Sequence[str]) -> None:
    upstream_target = len(migrations)
    # Read both versions under the same snapshot. Two simultaneous startups can
    # otherwise see the old upstream version and the new Windows marker.
    await db.execute("BEGIN")
    try:
        if await _read_versions(db) == (upstream_target, WINDOWS_SCHEMA_VERSION):
            return
    finally:
        await db.rollback()

    await db.execute("BEGIN IMMEDIATE")
    try:
        upstream_version, windows_version = await _read_versions(db)
        if (upstream_version, windows_version) == (upstream_target, WINDOWS_SCHEMA_VERSION):
            await db.commit()
            return

        schema = await db.execute_fetchall(_SCHEMA_QUERY)
        if upstream_version == LEGACY_WINDOWS_VERSION and windows_version is None:
            signature = _schema_signature(schema)
            legacy_schema = _expected_schema(
                migrations[:LAST_UPSTREAM_BEFORE_LEGACY_WINDOWS], legacy_windows=True
            )
            matches_legacy = signature == legacy_schema
            matches_upstream = upstream_target >= LEGACY_WINDOWS_VERSION and signature == _expected_schema(
                migrations[:LEGACY_WINDOWS_VERSION]
            )
            if matches_legacy and not matches_upstream:
                upstream_version = LAST_UPSTREAM_BEFORE_LEGACY_WINDOWS
            elif matches_legacy or not matches_upstream:
                raise RuntimeError(
                    "Unrecognized or ambiguous Sellbird SQLite schema at version 24. "
                    "Keep the profile and open it with the version of Sellbird that created it."
                )
        if not 0 <= upstream_version <= upstream_target:
            raise RuntimeError(
                f"Unsupported Sellbird SQLite schema version {upstream_version} "
                f"(expected up to {upstream_target}). "
                "Open this profile with a compatible version."
            )

        if (schema or upstream_version) and str(db_path) != ":memory:":
            await _backup_before_upgrade(Path(db_path))
        for script in migrations[upstream_version:]:
            await _execute_script_in_transaction(db, script)

        if windows_version is None:
            columns = await db.execute_fetchall("PRAGMA table_info(usage_log)")
            if all(column[1] != "antigravity_calls" for column in columns):
                await db.execute(WINDOWS_USAGE_COLUMN)
            await db.execute("CREATE TABLE sellbird_windows_schema (version INTEGER PRIMARY KEY)")
            await db.execute("INSERT INTO sellbird_windows_schema (version) VALUES (?)", (WINDOWS_SCHEMA_VERSION,))
        await db.execute(f"PRAGMA user_version = {upstream_target}")
        await db.commit()
    except BaseException:
        await db.rollback()
        raise
