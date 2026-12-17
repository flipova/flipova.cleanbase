"""Scénario complet contre de vrais serveurs locaux : analyse, ménage, désabonnement, RGPD."""
from __future__ import annotations

import imaplib
import os
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from effaceur.core import cleanup, discovery, evidence, gdpr, scanner, unsubscribe


def _msg(frm, subject, body="Bonjour", unsub=None, one_click=False, msgid=None, attach_kb=0, days_ago=0,
         in_reply_to=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, "demouser@example.com", subject
    m["Date"] = formatdate(time.time() - days_ago * 86400, localtime=True)
    m["Message-ID"] = msgid or make_msgid()
    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
    if unsub:
        m["List-Unsubscribe"] = unsub
        if one_click:
            m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m.set_content(body)
    if attach_kb:
        m.add_attachment(os.urandom(attach_kb * 1024), maintype="application", subtype="octet-stream",
                         filename="gros.bin")
    return bytes(m)


def _append(server, folder, raw):
    c = imaplib.IMAP4(server["host"], server["port"])
    c.login(server["user"], server["password"])
    c.append(folder, None, None, raw)
    c.logout()


def _server_count(server, folder):
    c = imaplib.IMAP4(server["host"], server["port"])
    c.login(server["user"], server["password"])
    typ, data = c.select(folder, readonly=True)
    c.logout()
    return int(data[0])


def _account(ctx, imap, smtp):
    aid = ctx.db.save_account({
        "label": "Test", "email": "demouser@example.com", "provider": "custom",
        "imap_host": imap["host"], "imap_port": imap["port"], "imap_security": "none",
        "smtp_host": smtp["host"], "smtp_port": smtp["port"], "smtp_security": "none",
        "username": imap["user"], "auth": "password", "enabled": 1})
    ctx.set_password(aid, imap["password"])
    return aid


def test_full_flow(ctx, imap_server, smtp_server, oneclick_server):
    aid = _account(ctx, imap_server, smtp_server)
    ok, msg = ctx.test_account(ctx.db.account(aid))
    assert ok, msg
    base_inbox = _server_count(imap_server, "INBOX")
    t0 = _server_count(imap_server, "Trash")  # les données de démo contiennent déjà des messages

    # -- données de test
    for i in range(3):
        _append(imap_server, "INBOX", _msg("Boutique <news@mail.boutique.fr>", f"Promo {i}",
                                           unsub=f"<{oneclick_server['url']}/u/1>", one_click=True))
    for i in range(2):
        _append(imap_server, "INBOX", _msg("Lettre <lettre@journal.com>", f"Edition {i}",
                                           unsub="<mailto:stop@journal.com?subject=unsubscribe>"))
    dup = _msg("Ami <ami@exemple.org>", "Photo", msgid="<doublon@exemple.org>")
    _append(imap_server, "INBOX", dup)
    _append(imap_server, "INBOX", dup)
    _append(imap_server, "INBOX", _msg("Bob <bob@exemple.org>", "Vieux pdf", attach_kb=1500, days_ago=800))
    _append(imap_server, "INBOX", _msg("Netflix <info@mailer.netflix.com>", "Bienvenue sur votre compte"))

    # -- analyse
    rep = scanner.scan_account(ctx, aid)
    assert not rep.errors, rep.errors
    assert rep.total >= base_inbox + 9
    o = cleanup.overview(ctx)
    assert o["duplicates"] == 1 and o["newsletters"] == 5
    top = {r["from_addr"]: r for r in cleanup.top_senders(ctx)}
    assert top["news@mail.boutique.fr"]["n"] == 3
    assert top["news@mail.boutique.fr"]["from_domain"] == "boutique.fr"

    # analyse incrémentale : rien de nouveau
    rep2 = scanner.scan_account(ctx, aid)
    assert rep2.new_messages == 0

    # -- gros messages / anciens
    big = cleanup.big_messages(ctx, min_kb=1000)
    assert len(big) == 1 and big[0]["has_attach"] == 1
    old = cleanup.select(ctx, cleanup.Criteria(older_than_days=365))
    assert any(r["subject"] == "Vieux pdf" for r in old)

    # -- simulation : rien ne bouge
    rows = cleanup.select(ctx, cleanup.Criteria(senders=["lettre@journal.com"]))
    res = cleanup.apply(ctx, rows, "trash", dry_run=True)
    assert res.affected == 2 and _server_count(imap_server, "Trash") == t0

    # -- doublons -> corbeille
    res = cleanup.apply(ctx, cleanup.duplicates(ctx), "trash")
    assert res.affected == 1 and not res.errors
    assert _server_count(imap_server, "Trash") == t0 + 1
    assert cleanup.overview(ctx)["duplicates"] == 0

    # -- marquer lus puis déplacer vers un nouveau dossier
    res = cleanup.apply(ctx, cleanup.select(ctx, cleanup.Criteria(domains=["boutique.fr"])), "read")
    assert res.affected == 3
    assert all("\\Seen" in r["flags"] for r in cleanup.select(ctx, cleanup.Criteria(domains=["boutique.fr"])))
    res = cleanup.apply(ctx, big, "move", target="Gros fichiers")
    assert res.affected == 1 and not res.errors
    assert _server_count(imap_server, "Gros fichiers") == 1

    # -- désabonnement : one-click HTTP local + mailto via SMTP
    cands = {c["from_addr"]: c for c in unsubscribe.newsletter_candidates(ctx)}
    c1 = cands["news@mail.boutique.fr"]
    r1 = unsubscribe.unsubscribe(ctx, aid, c1["from_addr"], c1["list_unsub"], bool(c1["one_click"]))
    assert r1.status == "ok" and r1.method == "one-click"
    assert oneclick_server["hits"][0][1] == b"List-Unsubscribe=One-Click"
    c2 = cands["lettre@journal.com"]
    r2 = unsubscribe.unsubscribe(ctx, aid, c2["from_addr"], c2["list_unsub"], bool(c2["one_click"]))
    assert r2.status == "ok" and r2.method == "mailto"
    assert smtp_server["sink"].messages[-1].rcpt_tos == ["stop@journal.com"]

    # -- règle : newsletters lues de boutique.fr -> corbeille
    cleanup.save_rule(ctx, "Promos boutique", cleanup.Criteria(domains=["boutique.fr"]), "trash")
    out = cleanup.run_rules(ctx, dry_run=False)
    assert out[0][1].affected == 3
    assert _server_count(imap_server, "Trash") == t0 + 4

    # -- corbeille vidée définitivement
    res = cleanup.empty_folder(ctx, aid, "trash")
    assert res.affected == t0 + 4 and _server_count(imap_server, "Trash") == 0

    # -- RGPD : profil, demande au courtier Sirdata, envoi SMTP
    gdpr.save_profile(ctx, {"full_name": "Marie Dupont", "email": "demouser@example.com", "city": "Lyon"})
    ctx.db.set_setting("requests_account", aid)
    rid = gdpr.create_request(ctx, "broker", "sirdata", aid)
    assert gdpr.create_request(ctx, "broker", "sirdata", aid) is None  # pas de doublon
    rep = gdpr.send_pending(ctx, delay=0)
    assert rep.sent == 1, rep.errors
    sent = smtp_server["sink"].messages[-1]
    assert sent.rcpt_tos == ["dpo@sirdata.fr"]
    import email as _email
    body = _email.message_from_bytes(sent.content).get_payload(decode=True).decode()
    assert "article 21" in body and "Marie Dupont" in body  # dpo@sirdata.fr -> modèle français
    req = ctx.db.one("SELECT * FROM requests WHERE id=?", (rid,))
    assert req["status"] == "sent" and req["due_at"] > time.time() + 29 * 86400

    # -- réponse du courtier -> classée "Aucune donnée"
    _append(imap_server, "INBOX", _msg("DPO Sirdata <dpo@sirdata.fr>", "Re: GDPR request",
                                       body="Hello, we could not find any records matching your details.",
                                       in_reply_to=req["message_id"]))
    scanner.scan_account(ctx, aid)
    assert gdpr.check_replies(ctx) == 1
    assert ctx.db.one("SELECT status FROM requests WHERE id=?", (rid,))["status"] == "no_data"

    # -- délais dépassés + relance
    rid2 = gdpr.create_request(ctx, "broker", "weborama", aid)
    gdpr.send_request(ctx, rid2)
    ctx.db.execute("UPDATE requests SET due_at=? WHERE id=?", (time.time() - 10, rid2))
    assert gdpr.refresh_deadlines(ctx) == 1
    gdpr.prepare_followup(ctx, rid2)
    gdpr.send_request(ctx, rid2)
    r2 = ctx.db.one("SELECT * FROM requests WHERE id=?", (rid2,))
    assert r2["status"] == "followed_up" and r2["resend_count"] == 1
    assert b"REMINDER" in smtp_server["sink"].messages[-1].content

    # -- découverte : Netflix (compte probable) et Sirdata (courtier)
    found = {d["domain"]: d for d in discovery.discover(ctx)}
    assert found["sirdata.fr"]["broker"]["id"] == "sirdata"
    assert found["netflix.com"]["account_likely"]
    assert found["netflix.com"]["company"] is not None

    # -- preuves
    path = evidence.export_html(ctx)
    html = open(path, encoding="utf-8").read()
    assert "Sirdata" in html and "Weborama" in html
    assert os.path.exists(evidence.export_csv(ctx))


def test_bad_password(ctx, imap_server, smtp_server):
    aid = _account(ctx, imap_server, smtp_server)
    ctx.set_password(aid, "faux")
    ok, msg = ctx.test_account(ctx.db.account(aid))
    assert not ok and "refus" in msg.lower()
