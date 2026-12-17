"""Analyse incrémentale des boîtes : met en cache les en-têtes (jamais les corps) dans SQLite."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .context import AppContext

MSG_COLS = ("account_id", "folder", "uid", "msgid", "from_name", "from_addr", "from_domain", "to_addr",
            "subject", "date_ts", "size", "flags", "list_unsub", "one_click", "has_attach",
            "fingerprint", "in_reply_to")

# Dossiers virtuels Gmail qui dupliquent les autres (on les ignore par défaut)
SKIP_SPECIAL = {"all", "flagged", "important"}


@dataclass
class ScanReport:
    account_id: int
    folders: int = 0
    new_messages: int = 0
    removed: int = 0
    total: int = 0
    errors: list[str] = field(default_factory=list)


ProgressCb = Callable[[str, float], None]


def scan_account(ctx: AppContext, account_id: int, folders: list[str] | None = None,
                 progress: ProgressCb | None = None, cancel: threading.Event | None = None,
                 include_virtual: bool = False) -> ScanReport:
    db = ctx.db
    report = ScanReport(account_id)
    say = progress or (lambda msg, frac: None)
    acct = db.account(account_id)
    if not acct:
        report.errors.append("Compte introuvable")
        return report
    say(f"Connexion à {acct['label']}…", 0.0)
    with ctx.open_imap(acct) as conn:
        all_folders = [f for f in conn.list_folders(refresh=True) if f.selectable]
        if folders:
            targets = [f for f in all_folders if f.name in folders]
        else:
            targets = [f for f in all_folders if include_virtual or f.special not in SKIP_SPECIAL]
        known = {f.name for f in all_folders}
        # dossiers disparus côté serveur
        for row in db.query("SELECT name FROM folders WHERE account_id=?", (account_id,)):
            if row["name"] not in known:
                db.execute("DELETE FROM messages WHERE account_id=? AND folder=?", (account_id, row["name"]))
                db.execute("DELETE FROM folders WHERE account_id=? AND name=?", (account_id, row["name"]))
        for f in all_folders:
            db.execute("INSERT INTO folders(account_id, name, display, special) VALUES(?,?,?,?) "
                       "ON CONFLICT(account_id, name) DO UPDATE SET display=excluded.display, "
                       "special=excluded.special", (account_id, f.name, f.display, f.special))
        for idx, f in enumerate(targets):
            if cancel and cancel.is_set():
                break
            base = idx / max(len(targets), 1)
            span = 1 / max(len(targets), 1)
            say(f"{acct['label']} · {f.display}", base)
            try:
                _scan_folder(ctx, conn, account_id, f.name, report,
                             lambda done, total: say(f"{acct['label']} · {f.display} ({done}/{total})",
                                                     base + span * (done / max(total, 1))), cancel)
                report.folders += 1
            except Exception as e:  # un dossier en erreur ne bloque pas les autres
                report.errors.append(f"{f.display} : {e}")
    report.total = db.scalar("SELECT COUNT(*) FROM messages WHERE account_id=?", (account_id,)) or 0
    db.execute("UPDATE accounts SET last_scan=? WHERE id=?", (time.time(), account_id))
    db.log("scan", account_id, None, report.new_messages,
           f"{report.folders} dossiers, {report.removed} retirés du cache")
    say("Analyse terminée", 1.0)
    return report


def _scan_folder(ctx: AppContext, conn, account_id: int, folder: str, report: ScanReport,
                 progress: Callable[[int, int], None], cancel: threading.Event | None) -> None:
    db = ctx.db
    info = conn.select(folder, readonly=True)
    row = db.one("SELECT uidvalidity, last_uid FROM folders WHERE account_id=? AND name=?", (account_id, folder))
    uidvalidity = info["uidvalidity"]
    if row and row["uidvalidity"] not in (None, uidvalidity):
        db.execute("DELETE FROM messages WHERE account_id=? AND folder=?", (account_id, folder))
    server_uids = conn.search("ALL") if info["exists"] else []
    cached = {r["uid"] for r in db.query("SELECT uid FROM messages WHERE account_id=? AND folder=?",
                                          (account_id, folder))}
    server_set = set(server_uids)
    gone = cached - server_set
    if gone:
        db.executemany("DELETE FROM messages WHERE account_id=? AND folder=? AND uid=?",
                       [(account_id, folder, u) for u in gone])
        report.removed += len(gone)
    new_uids = sorted(server_set - cached)
    batch: list[tuple] = []
    for rec in conn.fetch_headers(new_uids, progress=lambda d: progress(d, len(new_uids))):
        rec["account_id"], rec["folder"] = account_id, folder
        batch.append(tuple(rec.get(c) for c in MSG_COLS))
        if len(batch) >= 1000:
            _flush(db, batch)
            report.new_messages += len(batch)
            batch = []
        if cancel and cancel.is_set():
            break
    if batch:
        _flush(db, batch)
        report.new_messages += len(batch)
    db.execute("UPDATE folders SET uidvalidity=?, last_uid=?, total=? WHERE account_id=? AND name=?",
               (uidvalidity, max(server_uids) if server_uids else 0, len(server_uids), account_id, folder))


def _flush(db, rows: list[tuple]) -> None:
    db.executemany(f"INSERT OR REPLACE INTO messages({', '.join(MSG_COLS)}) "
                   f"VALUES({', '.join('?' for _ in MSG_COLS)})", rows)


def scan_all(ctx: AppContext, progress: ProgressCb | None = None,
             cancel: threading.Event | None = None) -> list[ScanReport]:
    reports = []
    for acct in ctx.db.accounts(enabled_only=True):
        if cancel and cancel.is_set():
            break
        try:
            reports.append(scan_account(ctx, acct["id"], progress=progress, cancel=cancel))
        except Exception as e:
            r = ScanReport(acct["id"])
            r.errors.append(str(e))
            reports.append(r)
    return reports
