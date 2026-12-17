"""Découverte des comptes et services qui détiennent tes données, à partir des mails reçus.

Chaque domaine expéditeur est rapproché du catalogue d'entreprises (contacts RGPD) et
des courtiers. Les mails de bienvenue, factures, réinitialisations de mot de passe…
signalent un compte probable : candidats idéaux à une demande de suppression.
"""
from __future__ import annotations

from collections import defaultdict

from . import catalog
from .context import AppContext

ACCOUNT_SIGNALS = (
    "bienvenue", "welcome", "confirm your", "confirmez votre", "vérifiez votre", "verify your",
    "votre compte", "your account", "mot de passe", "password", "inscription", "sign up", "signup",
    "activate", "activer", "identifiant", "login", "connexion", "commande", "order", "facture",
    "invoice", "receipt", "reçu", "abonnement", "subscription", "livraison", "shipping",
)


def discover(ctx: AppContext, min_messages: int = 1) -> list[dict]:
    rows = ctx.db.query(
        "SELECT from_domain, COUNT(*) n, MIN(date_ts) first, MAX(date_ts) last, "
        "COUNT(DISTINCT from_addr) senders, MAX(from_name) name, "
        "MAX(CASE WHEN list_unsub<>'' THEN 1 ELSE 0 END) news "
        "FROM messages WHERE from_domain<>'' GROUP BY from_domain HAVING n>=?", (min_messages,))
    subjects: dict[str, list[str]] = defaultdict(list)
    for r in ctx.db.query("SELECT from_domain, subject FROM messages WHERE from_domain<>''"):
        if len(subjects[r["from_domain"]]) < 200:
            subjects[r["from_domain"]].append((r["subject"] or "").lower())
    companies = catalog.company_by_domain()
    brokers = catalog.broker_by_domain()
    requested = {(r["kind"], r["target_id"]): r["status"] for r in ctx.db.query(
        "SELECT kind, target_id, status FROM requests ORDER BY id")}
    own = {a["email"].rsplit("@", 1)[-1].lower() for a in ctx.db.accounts()}
    out = []
    for r in rows:
        dom = r["from_domain"]
        if dom in own:
            continue
        hits = [s for s in subjects.get(dom, []) if any(k in s for k in ACCOUNT_SIGNALS)]
        comp = companies.get(dom)
        brk = brokers.get(dom)
        item = {
            "domain": dom, "messages": r["n"], "first": r["first"], "last": r["last"],
            "display": r["name"] or dom, "newsletter": bool(r["news"]),
            "account_likely": bool(hits), "signals": hits[:3],
            "company": comp, "broker": brk,
            "kind": "broker" if brk else ("company" if comp else ""),
            "target_id": (brk or {}).get("id") or (comp or {}).get("slug") or "",
        }
        item["request_status"] = requested.get((item["kind"], item["target_id"]), "")
        item["score"] = (3 if brk else 0) + (2 if hits else 0) + (1 if comp else 0) + min(r["n"], 50) / 50
        out.append(item)
    return sorted(out, key=lambda x: -x["score"])
