"""Fixtures pytest — tout passe par tmp_path, JAMAIS par data/memory.db."""

import pathlib
import sqlite3

import pytest

# Chemin de la vraie DB de prod : les tests n'ont PAS le droit d'y toucher.
_REAL_DB = pathlib.Path(__file__).resolve().parent / "data" / "memory.db"


@pytest.fixture(autouse=True)
def _forbid_real_db(monkeypatch):
    """INTERDIT : aucun test ne doit ouvrir/écrire data/memory.db (cas 6)."""
    real_connect = sqlite3.connect

    def guarded(database, *args, **kwargs):
        try:
            resolved = pathlib.Path(str(database)).resolve()
        except (OSError, ValueError):
            resolved = None
        if resolved == _REAL_DB:
            raise AssertionError(
                "INTERDIT : un test a tenté d'ouvrir data/memory.db "
                "(utiliser tmp_path)"
            )
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", guarded)


@pytest.fixture
def tmp_db(tmp_path):
    """Connexion sur une DB temporaire vierge (fermée en teardown)."""
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    yield conn
    conn.close()


# Schéma legacy EXACT (episodes/skills/kv d'avant 2.0, cf. memory.py).
_LEGACY_SCHEMA = """
    CREATE TABLE IF NOT EXISTS episodes (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        ts         REAL    NOT NULL,
        role       TEXT    NOT NULL,
        content    TEXT    NOT NULL,
        importance REAL    DEFAULT 0.5,
        embedding  TEXT    NOT NULL
    );
    CREATE TABLE IF NOT EXISTS skills (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        ts          REAL NOT NULL,
        name        TEXT UNIQUE NOT NULL,
        description TEXT NOT NULL,
        content     TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS kv (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        ts    REAL NOT NULL
    );
"""


@pytest.fixture
def legacy_db(tmp_path):
    """Connexion sur une DB au schéma legacy + 2 épisodes seed."""
    conn = sqlite3.connect(str(tmp_path / "legacy.db"))
    conn.executescript(_LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO episodes (ts,role,content,importance,embedding) "
        "VALUES (1000.0,'user','bonjour',0.5,'[]')"
    )
    conn.execute(
        "INSERT INTO episodes (ts,role,content,importance,embedding) "
        "VALUES (1001.0,'assistant','salut',0.7,'[0.1,0.2]')"
    )
    conn.commit()
    yield conn
    conn.close()
