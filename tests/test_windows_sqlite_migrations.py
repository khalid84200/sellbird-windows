import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from sellbird.state import MIGRATIONS, StateManager


DRAFT = ("Rendez-vous", "Bonjour, merci pour votre réponse.")
OLD_COUNTER = 7
PREVIOUS_WINDOWS_MIGRATION = "ALTER TABLE usage_log ADD COLUMN antigravity_calls INTEGER DEFAULT 0;"
UPSTREAM_V23 = MIGRATIONS[:23]
FUTURE_UPSTREAM_MIGRATION = """
    ALTER TABLE outbox ADD COLUMN source_note TEXT DEFAULT '';
    UPDATE outbox SET source_note = 'Repris; conservé';
"""


@pytest.fixture(autouse=True)
def pin_upstream_version(monkeypatch):
    monkeypatch.setattr("sellbird.state.MIGRATIONS", UPSTREAM_V23)


def _old_profile(db, *, windows):
    first_version = db.execute("PRAGMA user_version").fetchone()[0]
    for script in UPSTREAM_V23[first_version:]:
        db.executescript(script)
    if windows:
        db.executescript(PREVIOUS_WINDOWS_MIGRATION)
    db.execute(f"PRAGMA user_version = {24 if windows else 23}")
    db.execute("INSERT INTO outbox (id, subject, body) VALUES ('draft', ?, ?)", DRAFT)
    db.execute("INSERT INTO usage_log (id, date) VALUES ('usage', '2026-12-01')")
    if windows:
        db.execute("UPDATE usage_log SET antigravity_calls = ? WHERE id = 'usage'", (OLD_COUNTER,))
    db.commit()


def _assert_profile(db, expected_counter):
    assert db.execute("SELECT subject, body FROM outbox WHERE id = 'draft'").fetchone() == DRAFT
    assert db.execute("SELECT antigravity_calls FROM usage_log WHERE id = 'usage'").fetchone() == (expected_counter,)
    columns = db.execute("SELECT name FROM pragma_table_info('usage_log')").fetchall()
    assert columns.count(("antigravity_calls",)) == 1


@pytest.mark.asyncio
async def test_fresh_profile_tracks_windows_schema_separately(tmp_path):
    path = tmp_path / "sellbird.db"
    state = StateManager(path)
    await asyncio.gather(state.init_db(), state.init_db())
    await state.init_db()

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (23,)
        assert db.execute("SELECT version FROM sellbird_windows_schema").fetchall() == [(1,)]
        assert db.execute("SELECT name FROM pragma_table_info('usage_log') WHERE name = 'antigravity_calls'").fetchall() == [
            ("antigravity_calls",)
        ]
    assert not list(tmp_path.glob("*.bak"))


@pytest.mark.asyncio
async def test_upstream_v23_profile_gets_windows_column(tmp_path):
    path = tmp_path / "sellbird.db"
    with closing(sqlite3.connect(path)) as db:
        _old_profile(db, windows=False)

    await StateManager(path).init_db()

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, 0)
        assert db.execute("PRAGMA user_version").fetchone() == (23,)
    (snapshot,) = list(tmp_path.glob("sellbird.db.pre-migration-*.bak"))
    with closing(sqlite3.connect(snapshot)) as db:
        assert db.execute("SELECT subject, body FROM outbox WHERE id = 'draft'").fetchone() == DRAFT
        assert db.execute("SELECT name FROM pragma_table_info('usage_log') WHERE name = 'antigravity_calls'").fetchone() is None


@pytest.mark.asyncio
async def test_windows_v24_profile_keeps_nonzero_counter_and_wal_data(tmp_path):
    path = tmp_path / "sellbird.db"
    # Keep the original connection open so the seeded values remain in the WAL.
    with closing(sqlite3.connect(path)) as previous:
        previous.execute("PRAGMA journal_mode = WAL")
        previous.execute("PRAGMA wal_autocheckpoint = 0")
        _old_profile(previous, windows=True)
        assert (tmp_path / "sellbird.db-wal").stat().st_size > 0
        state = StateManager(path)
        await asyncio.gather(state.init_db(), state.init_db())

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("PRAGMA user_version").fetchone() == (23,)
        assert db.execute("SELECT version FROM sellbird_windows_schema").fetchall() == [(1,)]
    (snapshot,) = list(tmp_path.glob("sellbird.db.pre-migration-*.bak"))
    with closing(sqlite3.connect(snapshot)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("PRAGMA user_version").fetchone() == (24,)
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]


@pytest.mark.asyncio
async def test_v24_from_older_snapshot_has_the_same_windows_schema(tmp_path):
    path = tmp_path / "sellbird.db"
    fixture = Path(__file__).parent / "fixtures" / "pre_codex_harvey_0_2_1.sql"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(fixture.read_text(encoding="utf-8"))
        _old_profile(db, windows=True)

    await StateManager(path).init_db()

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("PRAGMA user_version").fetchone() == (23,)


@pytest.mark.asyncio
@pytest.mark.parametrize("transition_first", [False, True])
async def test_future_upstream_v24_runs_for_a_legacy_windows_profile(tmp_path, monkeypatch, transition_first):
    path = tmp_path / "sellbird.db"
    with closing(sqlite3.connect(path)) as db:
        _old_profile(db, windows=True)
    state = StateManager(path)
    if transition_first:
        await state.init_db()
    monkeypatch.setattr("sellbird.state.MIGRATIONS", [*UPSTREAM_V23, FUTURE_UPSTREAM_MIGRATION])

    await state.init_db()
    await state.init_db()

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("PRAGMA user_version").fetchone() == (24,)
        assert db.execute("SELECT source_note FROM outbox WHERE id = 'draft'").fetchone() == ("Repris; conservé",)
        assert db.execute("SELECT version FROM sellbird_windows_schema").fetchall() == [(1,)]


@pytest.mark.asyncio
async def test_recognized_future_upstream_v24_keeps_its_version(tmp_path, monkeypatch):
    path = tmp_path / "sellbird.db"
    with closing(sqlite3.connect(path)) as db:
        _old_profile(db, windows=False)
        db.executescript(FUTURE_UPSTREAM_MIGRATION)
        db.execute("PRAGMA user_version = 24")
        db.commit()
    monkeypatch.setattr("sellbird.state.MIGRATIONS", [*UPSTREAM_V23, FUTURE_UPSTREAM_MIGRATION])

    await StateManager(path).init_db()

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, 0)
        assert db.execute("PRAGMA user_version").fetchone() == (24,)
        assert db.execute("SELECT source_note FROM outbox WHERE id = 'draft'").fetchone() == ("Repris; conservé",)


@pytest.mark.asyncio
async def test_unknown_v24_with_gemini_column_is_refused_before_writes(tmp_path):
    path = tmp_path / "sellbird.db"
    with closing(sqlite3.connect(path)) as db:
        _old_profile(db, windows=True)
        db.execute("CREATE TABLE unknown_schema_change (value TEXT)")
        db.commit()
    original = path.read_bytes()

    with pytest.raises(RuntimeError, match="schema at version 24"):
        await StateManager(path).init_db()

    assert path.read_bytes() == original
    assert not list(tmp_path.glob("*.bak"))


@pytest.mark.asyncio
async def test_failed_migration_keeps_original_version_and_can_be_retried(tmp_path, monkeypatch):
    path = tmp_path / "sellbird.db"
    with closing(sqlite3.connect(path)) as db:
        _old_profile(db, windows=True)
        db.execute("INSERT INTO outbox (id, prospect_id) VALUES ('another-draft', 'another-prospect')")
        db.commit()
    state = StateManager(path)
    failed_migration = FUTURE_UPSTREAM_MIGRATION + "CREATE UNIQUE INDEX one_draft_only ON outbox ((1));"
    monkeypatch.setattr("sellbird.state.MIGRATIONS", [*UPSTREAM_V23, failed_migration])

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        await state.init_db()

    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("PRAGMA user_version").fetchone() == (24,)
        assert db.execute("SELECT name FROM pragma_table_info('outbox') WHERE name = 'source_note'").fetchone() is None
        assert db.execute("SELECT name FROM sqlite_schema WHERE name = 'sellbird_windows_schema'").fetchone() is None
    (snapshot,) = list(tmp_path.glob("sellbird.db.pre-migration-*.bak"))
    with closing(sqlite3.connect(snapshot)) as db:
        _assert_profile(db, OLD_COUNTER)
    monkeypatch.setattr("sellbird.state.MIGRATIONS", [*UPSTREAM_V23, FUTURE_UPSTREAM_MIGRATION])
    await state.init_db()
    with closing(sqlite3.connect(path)) as db:
        _assert_profile(db, OLD_COUNTER)
        assert db.execute("SELECT version FROM sellbird_windows_schema").fetchall() == [(1,)]
