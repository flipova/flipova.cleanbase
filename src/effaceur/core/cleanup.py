"""Outils de ménage : statistiques, sélection par critères, actions groupées, règles."""
from __future__ import annotations

import json
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Callable

from .context import AppContext

ACTIONS = {
    "trash": "Mettre à la corbeille",
    "delete": "Supprimer définitivement",
    "archive": "Archiver",
    "move": "Déplacer vers un dossier",
    "read": "Marquer comme lu",
    "unread": "Marquer comme non lu",
    "flag": "Marquer d'une étoile",
    "spam": "Envoyer dans les indésirables",
}

DAY = 86400


@dataclass
class Criteria:
    account_ids: list[int] = field(default_factory=list)
    folders: list[str] = field(default_factory=list)          # noms bruts
    folder_kinds: list[str] = field(default_factory=list)     # inbox, trash, junk, sent…
    senders: list[str] = field(default_factory=list)          # adresses exactes
    domains: list[str] = field(default_factory=list)          # domaines racine
    subject_contains: str = ""
    older_than_days: int = 0
    newer_than_days: int = 0
    larger_than_kb: int = 0
    newsletters_only: bool = False
    unread_only: bool = False
    read_only: bool = False
    with_attachments: bool = False
    uids: list[tuple[int, str, int]] = field(default_factory=list)  # sélection explicite

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str | dict) -> "Criteria":
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
        data["uids"] = [tuple(x) for x in data.get("uids", [])]
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def describe(self) -> str:
        bits = []
        if self.senders:
            bits.append(f"expéditeur(s) {', '.join(self.senders[:3])}{'…' if len(self.senders) > 3 else ''}")
        if self.domains:
            bits.append(f"domaine(s) {', '.join(self.domains[:3])}{'…' if len(self.domains) > 3 else ''}")
        if self.subject_contains:
            bits.append(f"objet contient « {self.subject_contains} »")
        if self.older_than_days:
            bits.append(f"plus de {self.older_than_days} jours")
        if self.newer_than_days:
            bits.append(f"moins de {self.newer_than_days} jours")
        if self.larger_than_kb:
            bits.append(f"plus de {self.larger_than_kb} Ko")
        if self.newsletters_only:
            bits.append("newsletters")
        if self.unread_only:
            bits.append("non lus")
        if self.read_only:
            bits.append("lus")
        if self.with_attachments:
            bits.append("avec pièces jointes")
        if self.folder_kinds:
            bits.append("dossiers : " + ", ".join(self.folder_kinds))
        return " · ".join(bits) or "tous les messages"


def _where(c: Criteria) -> tuple[str, list]:
    sql, p = ["1=1"], []
    if c.uids:
        ors = " OR ".join("(m.account_id=? AND m.folder=? AND m.uid=?)" for _ in c.uids)
        sql.append(f"({ors})")
        for t in c.uids:
            p.extend(t)
    if c.account_ids:
        sql.append(f"m.account_id IN ({','.join('?' * len(c.account_ids))})")
        p += c.account_ids
    if c.folders:
        sql.append(f"m.folder IN ({','.join('?' * len(c.folders))})")
        p += c.folders
    if c.folder_kinds:
        sql.append(f"f.special IN ({','.join('?' * len(c.folder_kinds))})")
        p += c.folder_kinds
    if c.senders:
        sql.append(f"m.from_addr IN ({','.join('?' * len(c.senders))})")
        p += [s.lower() for s in c.senders]
    if c.domains:
        sql.append(f"m.from_domain IN ({','.join('?' * len(c.domains))})")
        p += [d.lower() for d in c.domains]
    if c.subject_contains:
        sql.append("m.subject LIKE ?")
        p.append(f"%{c.subject_contains}%")
    now = time.time()
    if c.older_than_days:
        sql.append("m.date_ts < ?")
        p.append(now - c.older_than_days * DAY)
    if c.newer_than_days:
        sql.append("m.date_ts >= ?")
        p.append(now - c.newer_than_days * DAY)
    if c.larger_than_kb:
        sql.append("m.size > ?")
        p.append(c.larger_than_kb * 1024)
    if c.newsletters_only:
        sql.append("m.list_unsub <> ''")
    if c.unread_only:
        sql.append("m.flags NOT LIKE '%\\Seen%'")
    if c.read_only:
        sql.append("m.flags LIKE '%\\Seen%'")
    if c.with_attachments:
        sql.append("m.has_attach = 1")
    return " AND ".join(sql), p


_BASE = "FROM messages m LEFT JOIN folders f ON f.account_id=m.account_id AND f.name=m.folder"


def select(ctx: AppContext, c: Criteria, limit: int | None = None, order: str = "m.date_ts DESC") -> list[dict]:
    where, p = _where(c)
    sql = f"SELECT m.*, f.display AS folder_display, f.special {_BASE} WHERE {where} ORDER BY {order}"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return ctx.db.query(sql, p)


def count(ctx: AppContext, c: Criteria) -> tuple[int, int]:
    where, p = _where(c)
    row = ctx.db.one(f"SELECT COUNT(*) n, COALESCE(SUM(m.size),0) s {_BASE} WHERE {where}", p)
    return (row["n"], row["s"]) if row else (0, 0)


# --- statistiques ------------------------------------------------------------
def overview(ctx: AppContext) -> dict:
    db = ctx.db
    row = db.one("SELECT COUNT(*) n, COALESCE(SUM(size),0) s, "
                 "SUM(CASE WHEN list_unsub<>'' THEN 1 ELSE 0 END) news, "
                 "COUNT(DISTINCT from_addr) senders, "
                 "SUM(CASE WHEN flags NOT LIKE '%\\Seen%' THEN 1 ELSE 0 END) unread FROM messages") or {}
    dup = db.scalar("SELECT COALESCE(SUM(c-1),0) FROM (SELECT COUNT(*) c FROM messages "
                    "GROUP BY account_id, folder, fingerprint HAVING c>1)") or 0
    return {"messages": row.get("n") or 0, "size": row.get("s") or 0, "newsletters": row.get("news") or 0,
            "senders": row.get("senders") or 0, "unread": row.get("unread") or 0, "duplicates": dup,
            "accounts": db.scalar("SELECT COUNT(*) FROM accounts") or 0}


def top_senders(ctx: AppContext, account_ids: list[int] | None = None, limit: int = 200,
                search: str = "", newsletters_only: bool = False, by: str = "count") -> list[dict]:
    sql, p = ["1=1"], []
    if account_ids:
        sql.append(f"account_id IN ({','.join('?' * len(account_ids))})")
        p += account_ids
    if search:
        sql.append("(from_addr LIKE ? OR from_name LIKE ? OR subject LIKE ?)")
        p += [f"%{search}%"] * 3
    if newsletters_only:
        sql.append("list_unsub <> ''")
    order = {"count": "n DESC", "size": "s DESC", "recent": "last DESC"}.get(by, "n DESC")
    return ctx.db.query(
        f"SELECT from_addr, MAX(from_name) from_name, from_domain, COUNT(*) n, SUM(size) s, "
        f"MAX(date_ts) last, MIN(date_ts) first, "
        f"SUM(CASE WHEN flags NOT LIKE '%\\Seen%' THEN 1 ELSE 0 END) unread, "
        f"MAX(list_unsub) list_unsub, MAX(one_click) one_click, "
        f"GROUP_CONCAT(DISTINCT account_id) accounts "
        f"FROM messages WHERE {' AND '.join(sql)} GROUP BY from_addr ORDER BY {order} LIMIT {int(limit)}", p)


def top_domains(ctx: AppContext, limit: int = 200) -> list[dict]:
    return ctx.db.query(
        "SELECT from_domain, COUNT(*) n, SUM(size) s, COUNT(DISTINCT from_addr) senders, MAX(date_ts) last, "
        "MAX(CASE WHEN list_unsub<>'' THEN 1 ELSE 0 END) news FROM messages WHERE from_domain<>'' "
        f"GROUP BY from_domain ORDER BY n DESC LIMIT {int(limit)}")


def folder_stats(ctx: AppContext) -> list[dict]:
    return ctx.db.query(
        "SELECT a.label account, f.account_id, f.name, f.display, f.special, "
        "COUNT(m.uid) n, COALESCE(SUM(m.size),0) s FROM folders f JOIN accounts a ON a.id=f.account_id "
        "LEFT JOIN messages m ON m.account_id=f.account_id AND m.folder=f.name "
        "GROUP BY f.account_id, f.name ORDER BY s DESC")


def duplicates(ctx: AppContext) -> list[dict]:
    """Doublons dans un même dossier : on garde le plus ancien UID, on propose les autres."""
    groups = ctx.db.query(
        "SELECT account_id, folder, fingerprint, COUNT(*) c, MIN(uid) keep FROM messages "
        "WHERE fingerprint IS NOT NULL GROUP BY account_id, folder, fingerprint HAVING c>1")
    out = []
    for g in groups:
        out += ctx.db.query(
            "SELECT m.*, f.display folder_display FROM messages m LEFT JOIN folders f "
            "ON f.account_id=m.account_id AND f.name=m.folder "
            "WHERE m.account_id=? AND m.folder=? AND m.fingerprint=? AND m.uid<>?",
            (g["account_id"], g["folder"], g["fingerprint"], g["keep"]))
    return out


def big_messages(ctx: AppContext, min_kb: int = 1024, limit: int = 300) -> list[dict]:
    return select(ctx, Criteria(larger_than_kb=min_kb), limit=limit, order="m.size DESC")


# --- actions -------------------------------------------------------------------
@dataclass
class ActionResult:
    affected: int = 0
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False
    details: list[str] = field(default_factory=list)


def apply(ctx: AppContext, rows: list[dict], action: str, target: str = "", dry_run: bool = False,
          progress: Callable[[str, float], None] | None = None) -> ActionResult:
    """Applique une action à des lignes de `messages` (issues de select/top_senders…)."""
    if action not in ACTIONS:
        raise ValueError(f"Action inconnue : {action}")
    res = ActionResult(dry_run=dry_run)
    groups: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        groups[r["account_id"]][r["folder"]].append(int(r["uid"]))
    total = sum(len(u) for f in groups.values() for u in f.values()) or 1
    done = 0
    say = progress or (lambda m, f: None)
    for account_id, folders in groups.items():
        acct = ctx.db.account(account_id)
        if not acct:
            continue
        if dry_run:
            for folder, uids in folders.items():
                res.affected += len(uids)
                res.details.append(f"{acct['label']} / {folder} : {len(uids)} message(s)")
            continue
        try:
            with ctx.open_imap(acct) as conn:
                dest = _destination(conn, action, target)
                for folder, uids in folders.items():
                    say(f"{ACTIONS[action]} · {acct['label']} / {folder}", done / total)
                    if dest and dest == folder:
                        continue
                    conn.select(folder, readonly=False)
                    n = _do(conn, action, uids, dest)
                    _update_cache(ctx, account_id, folder, uids, action)
                    res.affected += n
                    done += len(uids)
                    ctx.db.log(action, account_id, folder, n, dest or "")
        except Exception as e:
            res.errors.append(f"{acct['label']} : {e}")
    say("Terminé", 1.0)
    return res


def _destination(conn, action: str, target: str) -> str | None:
    if action == "move":
        if not target:
            raise ValueError("Dossier de destination manquant")
        if target not in {f.name for f in conn.list_folders()}:
            conn.create_folder(target)
            conn.list_folders(refresh=True)
            from .mailparse import imap_utf7_encode
            target = imap_utf7_encode(target)
        return target
    if action == "archive":
        dest = conn.special_folder("archive") or conn.special_folder("all")
        if not dest:
            conn.create_folder("Archives")
            dest = conn.special_folder("archive") or "Archives"
        return dest
    if action == "spam":
        dest = conn.special_folder("junk")
        if not dest:
            raise ValueError("Dossier « indésirables » introuvable sur ce compte")
        return dest
    return None


def _do(conn, action: str, uids: list[int], dest: str | None) -> int:
    if action == "trash":
        return conn.delete(uids, permanent=False)
    if action == "delete":
        return conn.delete(uids, permanent=True)
    if action in ("archive", "move", "spam"):
        return conn.move(uids, dest)
    if action == "read":
        return conn.store_flags(uids, r"\Seen", True)
    if action == "unread":
        return conn.store_flags(uids, r"\Seen", False)
    if action == "flag":
        return conn.store_flags(uids, r"\Flagged", True)
    return 0


def _update_cache(ctx: AppContext, account_id: int, folder: str, uids: list[int], action: str) -> None:
    db = ctx.db
    if action in ("trash", "delete", "archive", "move", "spam"):
        db.executemany("DELETE FROM messages WHERE account_id=? AND folder=? AND uid=?",
                       [(account_id, folder, u) for u in uids])
    elif action in ("read", "unread", "flag"):
        flag = r"\Flagged" if action == "flag" else r"\Seen"
        for u in uids:
            row = db.one("SELECT flags FROM messages WHERE account_id=? AND folder=? AND uid=?",
                         (account_id, folder, u))
            if not row:
                continue
            flags = set((row["flags"] or "").split())
            (flags.discard if action == "unread" else flags.add)(flag)
            db.execute("UPDATE messages SET flags=? WHERE account_id=? AND folder=? AND uid=?",
                       (" ".join(sorted(flags)), account_id, folder, u))


def empty_folder(ctx: AppContext, account_id: int, kind: str = "trash", dry_run: bool = False) -> ActionResult:
    """Vide définitivement la corbeille ou les indésirables d'un compte."""
    res = ActionResult(dry_run=dry_run)
    acct = ctx.db.account(account_id)
    with ctx.open_imap(acct) as conn:
        folder = conn.special_folder(kind)
        if not folder:
            res.errors.append(f"Dossier {kind} introuvable")
            return res
        info = conn.select(folder, readonly=dry_run)
        uids = conn.search("ALL") if info["exists"] else []
        res.affected = len(uids)
        if not dry_run and uids:
            conn.delete(uids, permanent=True)
            ctx.db.execute("DELETE FROM messages WHERE account_id=? AND folder=?", (account_id, folder))
            ctx.db.log(f"vider-{kind}", account_id, folder, len(uids))
    return res


# --- règles automatiques ----------------------------------------------------------
def save_rule(ctx: AppContext, name: str, criteria: Criteria, action: str, target: str = "",
              account_id: int | None = None, rule_id: int | None = None, enabled: bool = True) -> int:
    if rule_id:
        ctx.db.execute("UPDATE rules SET name=?, criteria=?, action=?, target=?, account_id=?, enabled=? WHERE id=?",
                       (name, criteria.to_json(), action, target, account_id, int(enabled), rule_id))
        return rule_id
    cur = ctx.db.execute("INSERT INTO rules(name, enabled, account_id, criteria, action, target) VALUES(?,?,?,?,?,?)",
                         (name, int(enabled), account_id, criteria.to_json(), action, target))
    return int(cur.lastrowid)


def list_rules(ctx: AppContext) -> list[dict]:
    rules = ctx.db.query("SELECT * FROM rules ORDER BY id")
    for r in rules:
        r["criteria_obj"] = Criteria.from_json(r["criteria"])
    return rules


def run_rules(ctx: AppContext, dry_run: bool = False, rule_ids: list[int] | None = None) -> list[tuple[str, ActionResult]]:
    out = []
    for r in list_rules(ctx):
        if not r["enabled"] or (rule_ids and r["id"] not in rule_ids):
            continue
        c = r["criteria_obj"]
        if r["account_id"]:
            c.account_ids = [r["account_id"]]
        rows = select(ctx, c)
        res = apply(ctx, rows, r["action"], r["target"] or "", dry_run=dry_run)
        if not dry_run:
            ctx.db.execute("UPDATE rules SET last_run=? WHERE id=?", (time.time(), r["id"]))
        out.append((r["name"], res))
    return out


def human_size(n: float) -> str:
    for unit in ("o", "Ko", "Mo", "Go"):
        if abs(n) < 1024 or unit == "Go":
            return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} Go"
