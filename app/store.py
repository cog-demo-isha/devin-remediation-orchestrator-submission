"""Tiny SQLite store mapping each issue -> Devin session -> PR.

One connection per call keeps this thread-safe between the request handlers and
the background poller without any locking ceremony — fine at this scale.
"""
import os
import sqlite3
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_number    INTEGER UNIQUE,
    issue_title     TEXT,
    issue_url       TEXT,
    gate_source     TEXT,   -- policy | manual | unknown
    session_id      TEXT UNIQUE,
    session_url     TEXT,
    status          TEXT,   -- running | finished | failed | needs_attention | error
    status_enum     TEXT,   -- raw Devin status_enum
    pr_url          TEXT,
    remediated      INTEGER, -- 0/1/NULL
    confidence      REAL,
    structured_output TEXT, -- JSON blob from Devin
    created_at      TEXT,
    updated_at      TEXT
);
"""

MIGRATIONS = {
    "gate_source": "ALTER TABLE runs ADD COLUMN gate_source TEXT",
}


def _utcnow():
    return datetime.now(timezone.utc).isoformat()


def _conn():
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _conn() as c:
        c.executescript(SCHEMA)
        existing = {row["name"] for row in c.execute("PRAGMA table_info(runs)")}
        for column, statement in MIGRATIONS.items():
            if column not in existing:
                c.execute(statement)
        # Keep older demo rows useful after the schema gains gate_source.
        c.execute(
            """UPDATE runs
               SET gate_source = 'policy'
               WHERE gate_source IS NULL AND issue_title LIKE '%CVE-%'"""
        )


def create_run(issue_number, issue_title, issue_url, session_id, session_url, gate_source="unknown"):
    now = _utcnow()
    with _conn() as c:
        c.execute(
            """INSERT INTO runs (issue_number, issue_title, issue_url, gate_source, session_id,
                                 session_url, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?)""",
            (issue_number, issue_title, issue_url, gate_source, session_id, session_url, now, now),
        )


def update_run(session_id, **fields):
    fields["updated_at"] = _utcnow()
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [session_id]
    with _conn() as c:
        c.execute(f"UPDATE runs SET {cols} WHERE session_id = ?", vals)


def get_run_by_issue(issue_number):
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM runs WHERE issue_number = ?", (issue_number,)
        ).fetchone()
        return dict(row) if row else None


def get_active_runs():
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM runs WHERE status IN ('running', 'needs_attention')"
        ).fetchall()
        return [dict(r) for r in rows]


def list_runs():
    with _conn() as c:
        rows = c.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]
