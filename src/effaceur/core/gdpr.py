"""Demandes RGPD : création, envoi, suivi des délais, relances, analyse des réponses."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from . import catalog, mailparse, smtpsend, templates
from .context import AppContext

DAY = 86400
DEADLINE_DAYS = 30
FOLLOWUP_GRACE_DAYS = 15

STATUSES = {
    "draft": "Brouillon",
    "sent": "Envoyée",
    "replied": "Réponse reçue",
    "confirm_needed": "Lien à confirmer",
    "info_needed": "Infos demandées",
    "form_needed": "Formulaire à remplir",
    "done": "Effacé",
    "no_data": "Aucune donnée",
    "refused": "Refusée",
    "overdue": "En retard",
    "followed_up": "Relancée",
    "complaint": "Plainte CNIL",
    "manual": "À envoyer à la main",
    "error": "Erreur d'envoi",
}
FINAL = {"done", "no_data", "complaint"}

# Mots-clés de classification des réponses (anglais + français), du plus spécifique au plus général
CLASSIFIERS: list[tuple[str, tuple[str, ...]]] = [
    ("no_data", ("no record", "no records", "not find any", "could not find", "couldn't find", "no data",
                 "do not hold", "don't hold", "do not have any", "not in our database", "aucune donnée",
                 "pas de données", "ne détenons aucune", "aucune information vous concernant", "introuvable")),
    ("done", ("has been deleted", "have been deleted", "has been removed", "have been removed", "been erased",
              "successfully deleted", "successfully removed", "opted out", "suppression effectuée",
              "a été supprimé", "ont été supprimées", "ont été effacées", "a bien été prise en compte",
              "désinscription effective", "été effacées")),
    ("confirm_needed", ("confirm your request", "verify your email", "click the link", "click here to confirm",
                        "confirmation link", "confirmez votre demande", "cliquez sur le lien",
                        "lien de confirmation", "valider votre demande")),
    ("info_needed", ("verify your identity", "proof of identity", "copy of your id", "government-issued",
                     "passport", "driver's license", "pièce d'identité", "justificatif d'identité",
                     "vérifier votre identité")),
    ("form_needed", ("web form", "online form", "fill out", "privacy portal", "use our form",
                     "formulaire en ligne", "via notre formulaire", "remplir le formulaire")),
    ("refused", ("we are unable to", "cannot comply", "legitimate interest", "we decline",
                 "ne pouvons pas donner suite", "intérêt légitime", "refus")),
]


def classify(text: str) -> str:
    t = (text or "").lower()
    for status, words in CLASSIFIERS:
        if any(w in t for w in words):
            return status
    return "replied"


def get_profile(ctx: AppContext) -> dict:
    return ctx.db.get_setting("profile", {}) or {}


def save_profile(ctx: AppContext, profile: dict) -> None:
    ctx.db.set_setting("profile", {k: (v or "").strip() for k, v in profile.items()})


def profile_ready(profile: dict) -> bool:
    return bool(profile.get("full_name") and profile.get("email"))


# --- création ---------------------------------------------------------------
def _existing(ctx: AppContext, kind: str, target_id: str) -> dict | None:
    return ctx.db.one("SELECT * FROM requests WHERE kind=? AND target_id=? ORDER BY id DESC LIMIT 1",
                      (kind, target_id))


def create_request(ctx: AppContext, kind: str, target_id: str, account_id: int | None,
                   lang: str | None = None, request_type: str = "erasure", force: bool = False) -> int | None:
    """kind = broker | company. Retourne l'id, ou None si une demande active existe déjà."""
    if kind == "broker":
        t = catalog.broker(target_id)
        if not t:
            raise ValueError(f"Courtier inconnu : {target_id}")
        name, email, domain = t["name"], t.get("email", ""), t.get("domain", "")
        form = t.get("opt_out_url", "")
        countries = t.get("countries")
    else:
        t = catalog.company(target_id)
        if not t:
            raise ValueError(f"Entreprise inconnue : {target_id}")
        name, email = t["name"], t.get("email", "")
        domain = t["domains"][0] if t.get("domains") else ""
        form = t.get("webform", "")
        countries = t.get("countries")
    prev = _existing(ctx, kind, target_id)
    if prev and not force and prev["status"] not in FINAL | {"error"}:
        return None
    lang = lang or catalog.preferred_lang(domain, email, countries)
    profile = get_profile(ctx)
    subject, body = templates.render(request_type, lang, profile, name)
    method = "smtp" if email else ("form" if form else "manual")
    status = "draft" if email else ("form_needed" if form else "manual")
    notes = f"Formulaire : {form}" if not email and form else ""
    cur = ctx.db.execute(
        "INSERT INTO requests(kind, target_id, target_name, target_email, target_domain, account_id, lang, "
        "method, status, created_at, subject, body, notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (kind, target_id, name, email, mailparse.root_domain(domain) if domain else
         mailparse.root_domain(mailparse.domain_of(email)), account_id, lang, method, status, time.time(),
         subject, body, notes))
    return int(cur.lastrowid)


def create_many(ctx: AppContext, kind: str, target_ids: list[str], account_id: int | None,
                force: bool = False) -> tuple[int, int]:
    created = skipped = 0
    for tid in target_ids:
        if create_request(ctx, kind, tid, account_id, force=force):
            created += 1
        else:
            skipped += 1
    return created, skipped


# --- envoi ----------------------------------------------------------------------
@dataclass
class SendReport:
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def send_request(ctx: AppContext, request_id: int, account_id: int | None = None) -> None:
    r = ctx.db.one("SELECT * FROM requests WHERE id=?", (request_id,))
    if not r or not r["target_email"]:
        raise ValueError("Demande sans adresse email : à traiter via le formulaire ou à la main.")
    acct_id = account_id or r["account_id"] or ctx.db.get_setting("requests_account")
    acct = ctx.db.account(int(acct_id)) if acct_id else None
    if not acct:
        raise ValueError("Choisis le compte mail d'envoi dans Réglages > Profil RGPD.")
    profile = get_profile(ctx)
    msg = smtpsend.build_message(acct["email"], r["target_email"], r["subject"], r["body"],
                                 sender_name=profile.get("full_name", ""))
    try:
        mid = ctx.send(acct, msg)
    except Exception as e:
        ctx.db.execute("UPDATE requests SET status='error', notes=? WHERE id=?", (str(e), request_id))
        raise
    now = time.time()
    followup = r["status"] in ("overdue",) and r["sent_at"]
    if followup:
        ctx.db.execute("UPDATE requests SET status='followed_up', resend_count=resend_count+1, due_at=?, "
                       "message_id=? WHERE id=?", (now + FOLLOWUP_GRACE_DAYS * DAY, mid, request_id))
    else:
        ctx.db.execute("UPDATE requests SET status='sent', sent_at=?, due_at=?, message_id=?, account_id=? "
                       "WHERE id=?", (now, now + DEADLINE_DAYS * DAY, mid, acct["id"], request_id))
    ctx.db.log("demande-rgpd", acct["id"], None, 1, f"{r['target_name']} <{r['target_email']}>")


def send_pending(ctx: AppContext, account_id: int | None = None, limit: int = 200, delay: float = 2.0,
                 progress: Callable[[str, float], None] | None = None,
                 cancel=None) -> SendReport:
    rep = SendReport()
    rows = ctx.db.query("SELECT id, target_name FROM requests WHERE status IN ('draft','error') AND "
                        "target_email<>'' ORDER BY id LIMIT ?", (limit,))
    for i, r in enumerate(rows):
        if cancel and cancel.is_set():
            break
        if progress:
            progress(f"Envoi à {r['target_name']}", i / max(len(rows), 1))
        try:
            send_request(ctx, r["id"], account_id)
            rep.sent += 1
        except Exception as e:
            rep.failed += 1
            rep.errors.append(f"{r['target_name']} : {e}")
        if delay and i < len(rows) - 1:
            time.sleep(delay)
    if progress:
        progress("Envois terminés", 1.0)
    return rep


def prepare_followup(ctx: AppContext, request_id: int) -> None:
    """Remplace le corps par une relance (à envoyer ensuite avec send_request)."""
    r = ctx.db.one("SELECT * FROM requests WHERE id=?", (request_id,))
    subject, body = templates.render("followup", r["lang"] or "en", get_profile(ctx), r["target_name"],
                                     sent_ts=r["sent_at"])
    ctx.db.execute("UPDATE requests SET subject=?, body=?, status='overdue' WHERE id=?",
                   (subject, body, request_id))


def mark(ctx: AppContext, request_id: int, status: str, note: str = "") -> None:
    if status not in STATUSES:
        raise ValueError(status)
    now = time.time()
    if status == "sent":  # envoyé à la main / formulaire rempli
        ctx.db.execute("UPDATE requests SET status='sent', sent_at=COALESCE(sent_at, ?), due_at=COALESCE(due_at, ?), "
                       "notes=TRIM(notes || ' ' || ?) WHERE id=?", (now, now + DEADLINE_DAYS * DAY, note, request_id))
    else:
        ctx.db.execute("UPDATE requests SET status=?, notes=TRIM(notes || ' ' || ?) WHERE id=?",
                       (status, note, request_id))


def refresh_deadlines(ctx: AppContext) -> int:
    """Passe en « en retard » les demandes dont le délai est dépassé sans réponse finale."""
    cur = ctx.db.execute("UPDATE requests SET status='overdue' WHERE status IN ('sent','followed_up','replied') "
                         "AND due_at IS NOT NULL AND due_at < ?", (time.time(),))
    return cur.rowcount


def due_for_renewal(ctx: AppContext, every_days: int = 90) -> list[dict]:
    """Courtiers à re-solliciter (les données réapparaissent souvent) : terminées depuis X jours."""
    return ctx.db.query("SELECT * FROM requests WHERE kind='broker' AND status IN ('done','no_data') "
                        "AND sent_at < ?", (time.time() - every_days * DAY,))


def stats(ctx: AppContext) -> dict:
    rows = ctx.db.query("SELECT status, COUNT(*) n FROM requests GROUP BY status")
    out = {r["status"]: r["n"] for r in rows}
    out["total"] = sum(out.values())
    return out


# --- réponses -----------------------------------------------------------------
def check_replies(ctx: AppContext, fetch_bodies: bool = True,
                  progress: Callable[[str, float], None] | None = None) -> int:
    """Associe les messages en cache aux demandes (par In-Reply-To ou domaine expéditeur) et les classe.

    À lancer après une analyse des boîtes (scanner) pour que le cache soit à jour.
    """
    db = ctx.db
    reqs = db.query("SELECT * FROM requests WHERE sent_at IS NOT NULL AND status NOT IN ('complaint')")
    by_mid = {r["message_id"]: r for r in reqs if r["message_id"]}
    by_domain: dict[str, list[dict]] = {}
    for r in reqs:
        for d in {r["target_domain"], mailparse.root_domain(mailparse.domain_of(r["target_email"] or ""))}:
            if d:
                by_domain.setdefault(d, []).append(r)
    min_sent = min((r["sent_at"] for r in reqs), default=time.time())
    candidates = db.query("SELECT m.*, f.special FROM messages m LEFT JOIN folders f ON f.account_id=m.account_id "
                          "AND f.name=m.folder WHERE m.date_ts >= ? AND COALESCE(f.special,'') NOT IN "
                          "('sent','drafts','trash')", (min_sent - DAY,))
    found = 0
    pending_fetch: dict[int, list[tuple[dict, dict]]] = {}
    for m in candidates:
        req = by_mid.get(m.get("in_reply_to") or "")
        if not req:
            for r in by_domain.get(m["from_domain"] or "", []):
                if m["date_ts"] and m["date_ts"] >= r["sent_at"] - 3600:
                    req = r
                    break
        if not req:
            continue
        if db.one("SELECT id FROM replies WHERE account_id=? AND folder=? AND uid=?",
                  (m["account_id"], m["folder"], m["uid"])):
            continue
        pending_fetch.setdefault(m["account_id"], []).append((m, req))
    total = sum(len(v) for v in pending_fetch.values()) or 1
    done = 0
    for account_id, items in pending_fetch.items():
        conn = None
        try:
            if fetch_bodies:
                conn = ctx.open_imap(account_id)
            current = None
            for m, req in items:
                text = m["subject"] or ""
                if conn:
                    try:
                        if current != m["folder"]:
                            conn.select(m["folder"], readonly=True)
                            current = m["folder"]
                        text += "\n" + conn.fetch_text(m["uid"])
                    except Exception:
                        pass
                status = classify(text)
                db.execute("INSERT OR IGNORE INTO replies(request_id, account_id, folder, uid, ts, from_addr, subject, "
                           "snippet, classification) VALUES(?,?,?,?,?,?,?,?,?)",
                           (req["id"], account_id, m["folder"], m["uid"], m["date_ts"], m["from_addr"],
                            m["subject"], text[:600], status))
                cur = db.one("SELECT status FROM requests WHERE id=?", (req["id"],))
                if cur and cur["status"] not in FINAL:
                    db.execute("UPDATE requests SET status=?, last_reply_at=? WHERE id=?",
                               (status, m["date_ts"], req["id"]))
                found += 1
                done += 1
                if progress:
                    progress(f"Réponse de {req['target_name']}", done / total)
        finally:
            if conn:
                conn.logout()
    return found
