"""Base SQLite locale : comptes, cache des en-têtes, journal, règles, demandes RGPD."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any, Iterable

from . import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    email TEXT NOT NULL,
    provider TEXT DEFAULT 'custom',
    imap_host TEXT NOT NULL,
    imap_port INTEGER NOT NULL DEFAULT 993,
    imap_security TEXT NOT NULL DEFAULT 'ssl',      -- ssl | starttls | none
    smtp_host TEXT,
    smtp_port INTEGER DEFAULT 465,
    smtp_security TEXT DEFAULT 'ssl',               -- ssl | starttls | none
    username TEXT NOT NULL,
    auth TEXT NOT NULL DEFAULT 'password',          -- password | oauth_google | oauth_microsoft
    enabled INTEGER NOT NULL DEFAULT 1,
    last_scan REAL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS folders (
    account_id INTEGER NOT NULL,
    name TEXT NOT NULL,                              -- nom IMAP brut (UTF-7 modifié)
    display TEXT NOT NULL,
    special TEXT DEFAULT '',                         -- inbox|trash|junk|sent|drafts|archive|all|''
    uidvalidity INTEGER,
    last_uid INTEGER DEFAULT 0,
    total INTEGER DEFAULT 0,
    PRIMARY KEY (account_id, name)
);
CREATE TABLE IF NOT EXISTS messages (
    account_id INTEGER NOT NULL,
    folder TEXT NOT NULL,
    uid INTEGER NOT NULL,
    msgid TEXT,
    from_name TEXT,
    from_addr TEXT,
    from_domain TEXT,
    to_addr TEXT,
    subject TEXT,
    date_ts REAL,
    size INTEGER,
    flags TEXT,
    list_unsub TEXT,
    one_click INTEGER DEFAULT 0,
    has_attach INTEGER DEFAULT 0,
    fingerprint TEXT,
    in_reply_to TEXT,
    PRIMARY KEY (account_id, folder, uid)
);
CREATE INDEX IF NOT EXISTS idx_msg_from ON messages(from_addr);
CREATE INDEX IF NOT EXISTS idx_msg_domain ON messages(from_domain);
CREATE INDEX IF NOT EXISTS idx_msg_date ON messages(date_ts);
CREATE INDEX IF NOT EXISTS idx_msg_fp ON messages(fingerprint);
CREATE TABLE IF NOT EXISTS actions_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    account_id INTEGER,
    action TEXT NOT NULL,
    folder TEXT,
    count INTEGER DEFAULT 0,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    account_id INTEGER,                              -- NULL = tous les comptes
    criteria TEXT NOT NULL,                          -- JSON (voir cleanup.Criteria)
    action TEXT NOT NULL,                            -- trash | delete | archive | move | read | flag
    target TEXT DEFAULT '',
    last_run REAL
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                              -- broker | company
    target_id TEXT NOT NULL,
    target_name TEXT NOT NULL,
    target_email TEXT,
    target_domain TEXT,
    account_id INTEGER,
    lang TEXT DEFAULT 'en',
    method TEXT DEFAULT 'smtp',                      -- smtp | manual | form
    status TEXT NOT NULL DEFAULT 'draft',
    created_at REAL NOT NULL,
    sent_at REAL,
    due_at REAL,
    last_reply_at REAL,
    resend_count INTEGER DEFAULT 0,
    message_id TEXT,
    subject TEXT,
    body TEXT,
    notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_req_target ON requests(kind, target_id);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL,
    account_id INTEGER,
    folder TEXT,
    uid INTEGER,
    ts REAL,
    from_addr TEXT,
    subject TEXT,
    snippet TEXT,
    classification TEXT,
    UNIQUE (account_id, folder, uid)
);
CREATE TABLE IF NOT EXISTS unsubscribes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    account_id INTEGER,
    sender TEXT NOT NULL,
    method TEXT,
    target TEXT,
    status TEXT,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Database:
    """Petit wrapper thread-safe (l'interface lance les tâches longues dans des threads)."""

    def __init__(self, path: str | None = None):
        self.path = path or paths.db_path()
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- primitives ------------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self._lock:
            self._conn.executemany(sql, rows)
            self._conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        with self._lock:
            row = self._conn.execute(sql, tuple(params)).fetchone()
            return row[0] if row else None

    # --- réglages --------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            return default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, json.dumps(value, ensure_ascii=False)))

    # --- journal ---------------------------------------------------------
    def log(self, action: str, account_id: int | None = None, folder: str | None = None,
            count: int = 0, detail: str = "") -> None:
        self.execute("INSERT INTO actions_log(ts, account_id, action, folder, count, detail) "
                     "VALUES(?,?,?,?,?,?)", (time.time(), account_id, action, folder, count, detail))

    # --- comptes ---------------------------------------------------------
    def accounts(self, enabled_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM accounts" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY id"
        return self.query(sql)

    def account(self, account_id: int) -> dict | None:
        return self.one("SELECT * FROM accounts WHERE id=?", (account_id,))

    def save_account(self, data: dict) -> int:
        cols = ("label", "email", "provider", "imap_host", "imap_port", "imap_security",
                "smtp_host", "smtp_port", "smtp_security", "username", "auth", "enabled")
        values = [data.get(c) for c in cols]
        if data.get("id"):
            self.execute(f"UPDATE accounts SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                         values + [data["id"]])
            return int(data["id"])
        cur = self.execute(f"INSERT INTO accounts({', '.join(cols)}, created_at) "
                           f"VALUES({', '.join('?' for _ in cols)}, ?)", values + [time.time()])
        return int(cur.lastrowid)

    def delete_account(self, account_id: int) -> None:
        for table in ("messages", "folders"):
            self.execute(f"DELETE FROM {table} WHERE account_id=?", (account_id,))
        self.execute("DELETE FROM rules WHERE account_id=?", (account_id,))
        self.execute("DELETE FROM accounts WHERE id=?", (account_id,))
