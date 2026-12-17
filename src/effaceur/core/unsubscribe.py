"""Désabonnement des newsletters via l'en-tête List-Unsubscribe.

Ordre de préférence :
 1. RFC 8058 « one-click » : POST HTTPS automatique, sans ouvrir de page.
 2. mailto: : envoi d'un email de désinscription depuis le compte concerné.
 3. lien web classique : à ouvrir dans le navigateur (confirmation souvent demandée).
"""
from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import smtpsend
from .context import AppContext

USER_AGENT = "Mozilla/5.0 (compatible; Effaceur/1.0; +https://github.com/)"


@dataclass
class UnsubResult:
    sender: str
    method: str          # one-click | mailto | web | none
    status: str          # ok | manual | error
    target: str = ""
    detail: str = ""


def _split(list_unsub: str) -> tuple[list[str], list[str]]:
    urls = [u for u in (list_unsub or "").split() if u]
    return [u for u in urls if u.lower().startswith("https://") or u.lower().startswith("http://")], \
           [u for u in urls if u.lower().startswith("mailto:")]


def _allowed(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https":
        return True
    # HTTP accepté uniquement en local (tests, passerelles auto-hébergées)
    return parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")


def one_click(url: str, timeout: int = 20) -> tuple[bool, str]:
    if not _allowed(url):
        return False, "one-click refusé hors HTTPS"
    req = urllib.request.Request(url, data=b"List-Unsubscribe=One-Click", method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded",
                                          "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300, f"HTTP {resp.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except (urllib.error.URLError, OSError) as e:
        return False, str(getattr(e, "reason", e))


def parse_mailto(uri: str) -> tuple[str, str, str]:
    parsed = urllib.parse.urlparse(uri)
    to = urllib.parse.unquote(parsed.path)
    qs = urllib.parse.parse_qs(parsed.query)
    subject = qs.get("subject", ["unsubscribe"])[0]
    body = qs.get("body", ["unsubscribe"])[0]
    return to, subject, body


def unsubscribe(ctx: AppContext, account_id: int, sender: str, list_unsub: str,
                one_click_ok: bool) -> UnsubResult:
    https, mailtos = _split(list_unsub)
    res = UnsubResult(sender, "none", "error", detail="Aucun lien de désinscription")
    if one_click_ok and https:
        ok, detail = one_click(https[0])
        res = UnsubResult(sender, "one-click", "ok" if ok else "error", https[0], detail)
    if res.status != "ok" and mailtos:
        to, subject, body = parse_mailto(mailtos[0])
        acct = ctx.db.account(account_id)
        try:
            msg = smtpsend.build_message(acct["email"], to, subject, body)
            ctx.send(acct, msg)
            res = UnsubResult(sender, "mailto", "ok", to, "email de désinscription envoyé")
        except Exception as e:
            res = UnsubResult(sender, "mailto", "error", to, str(e))
    if res.status != "ok" and https:
        res = UnsubResult(sender, "web", "manual", https[0], "À ouvrir dans le navigateur")
    ctx.db.execute("INSERT INTO unsubscribes(ts, account_id, sender, method, target, status, detail) "
                   "VALUES(?,?,?,?,?,?,?)", (time.time(), account_id, sender, res.method, res.target,
                                             res.status, res.detail))
    return res


def newsletter_candidates(ctx: AppContext, account_ids: list[int] | None = None) -> list[dict]:
    """Expéditeurs ayant un List-Unsubscribe, avec le dernier lien connu et l'état de désinscription."""
    sql, p = "list_unsub <> ''", []
    if account_ids:
        sql += f" AND account_id IN ({','.join('?' * len(account_ids))})"
        p += account_ids
    rows = ctx.db.query(
        f"SELECT from_addr, MAX(from_name) from_name, from_domain, account_id, COUNT(*) n, SUM(size) s, "
        f"MAX(date_ts) last, SUM(CASE WHEN flags NOT LIKE '%\\Seen%' THEN 1 ELSE 0 END) unread "
        f"FROM messages WHERE {sql} GROUP BY from_addr, account_id ORDER BY n DESC", p)
    done = {(r["sender"], r["account_id"]): r for r in ctx.db.query(
        "SELECT sender, account_id, status, method, MAX(ts) ts FROM unsubscribes GROUP BY sender, account_id")}
    for r in rows:
        latest = ctx.db.one("SELECT list_unsub, one_click FROM messages WHERE from_addr=? AND account_id=? "
                            "AND list_unsub<>'' ORDER BY date_ts DESC LIMIT 1", (r["from_addr"], r["account_id"]))
        r["list_unsub"] = latest["list_unsub"] if latest else ""
        r["one_click"] = latest["one_click"] if latest else 0
        d = done.get((r["from_addr"], r["account_id"]))
        r["unsub_status"] = d["status"] if d else ""
        r["unsub_method"] = d["method"] if d else ""
        # Toujours actif après désinscription ? (messages reçus plus de 3 jours après)
        r["still_sending"] = bool(d and r["last"] and r["last"] > d["ts"] + 3 * 86400)
    return rows
