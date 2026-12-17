"""Ligne de commande (automatisation, cron, serveurs sans écran).

Mot de passe du coffre : variable EFFACEUR_PASSWORD, sinon demandé au clavier.
Les actions destructrices sont en simulation par défaut : ajouter --appliquer.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from effaceur import __version__
from effaceur.core import catalog, cleanup, discovery, evidence, gdpr, providers, scanner, unsubscribe
from effaceur.core.context import AppContext


def _ctx(create: bool = False) -> AppContext:
    ctx = AppContext()
    pw = os.environ.get("EFFACEUR_PASSWORD") or ""
    if not ctx.vault.exists():
        if not create:
            sys.exit("Coffre absent : lance d'abord `effaceur-cli init`.")
        pw = pw or getpass.getpass("Nouveau mot de passe maître : ")
        ctx.vault.create(pw)
        return ctx
    pw = pw or getpass.getpass("Mot de passe maître : ")
    if not ctx.vault.unlock(pw):
        sys.exit("Mot de passe maître incorrect.")
    return ctx


def _progress(msg: str, frac: float) -> None:
    print(f"\r[{int(frac * 100):3d}%] {msg[:90]:<90}", end="", flush=True)
    if frac >= 1:
        print()


def _criteria(a) -> cleanup.Criteria:
    return cleanup.Criteria(
        account_ids=a.compte or [], senders=a.expediteur or [], domains=a.domaine or [],
        subject_contains=a.objet or "", older_than_days=a.plus_vieux_que or 0,
        larger_than_kb=a.plus_gros_que or 0, newsletters_only=a.newsletters,
        unread_only=a.non_lus, folder_kinds=a.type_dossier or [])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="effaceur-cli", description="Effaceur en ligne de commande")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="créer le coffre chiffré")
    p = sub.add_parser("compte-ajout", help="ajouter une boîte mail (mot de passe)")
    p.add_argument("email")
    p.add_argument("--fournisseur", choices=sorted(providers.PROVIDERS))
    p.add_argument("--imap")
    p.add_argument("--smtp")
    p.add_argument("--utilisateur")
    p.add_argument("--securite", choices=["ssl", "starttls", "none"], help="force la sécurité IMAP et SMTP")
    sub.add_parser("comptes", help="lister les comptes")
    p = sub.add_parser("analyser", help="analyser les boîtes (cache des en-têtes)")
    p.add_argument("--compte", type=int)
    sub.add_parser("stats", help="vue d'ensemble")
    p = sub.add_parser("expediteurs", help="top expéditeurs")
    p.add_argument("-n", type=int, default=30)
    p.add_argument("--tri", choices=["count", "size", "recent"], default="count")

    p = sub.add_parser("nettoyer", help="action groupée selon des critères")
    p.add_argument("action", choices=sorted(cleanup.ACTIONS))
    p.add_argument("--cible", default="", help="dossier pour l'action move")
    p.add_argument("--compte", type=int, action="append")
    p.add_argument("--expediteur", action="append")
    p.add_argument("--domaine", action="append")
    p.add_argument("--objet")
    p.add_argument("--plus-vieux-que", type=int, help="jours")
    p.add_argument("--plus-gros-que", type=int, help="Ko")
    p.add_argument("--newsletters", action="store_true")
    p.add_argument("--non-lus", action="store_true")
    p.add_argument("--type-dossier", action="append", help="inbox, junk, trash, sent…")
    p.add_argument("--appliquer", action="store_true")

    p = sub.add_parser("vider", help="vider corbeille ou indésirables")
    p.add_argument("compte", type=int)
    p.add_argument("--type", choices=["trash", "junk"], default="trash")
    p.add_argument("--appliquer", action="store_true")
    p = sub.add_parser("desabonner", help="se désabonner des newsletters")
    p.add_argument("--min", type=int, default=3, help="nb minimum de mails de l'expéditeur")
    p.add_argument("--appliquer", action="store_true")
    p = sub.add_parser("regles", help="exécuter les règles enregistrées")
    p.add_argument("--appliquer", action="store_true")

    p = sub.add_parser("courtiers", help="créer les demandes pour tous les courtiers")
    p.add_argument("--pays", default="FR")
    p.add_argument("--region", action="append", choices=["eu", "global", "us"])
    p.add_argument("--compte", type=int, required=True)
    p = sub.add_parser("envoyer", help="envoyer les demandes en attente")
    p.add_argument("--compte", type=int)
    p.add_argument("--max", type=int, default=100)
    sub.add_parser("reponses", help="analyser les réponses des courtiers (après `analyser`)")
    sub.add_parser("decouverte", help="services qui détiennent probablement tes données")
    sub.add_parser("preuves", help="exporter le dossier de preuves HTML")
    p = sub.add_parser("profil", help="définir le profil RGPD")
    for k in ("nom", "email", "telephone", "adresse", "cp", "ville", "pays", "autres-emails"):
        p.add_argument(f"--{k}")

    a = ap.parse_args(argv)

    if a.cmd == "init":
        _ctx(create=True)
        print("Coffre créé.")
        return
    ctx = _ctx()

    if a.cmd == "compte-ajout":
        data = providers.account_defaults(a.email, a.fournisseur)
        if a.imap:
            host, _, port = a.imap.partition(":")
            data.update(imap_host=host, imap_port=int(port or 993))
        if a.smtp:
            host, _, port = a.smtp.partition(":")
            data.update(smtp_host=host, smtp_port=int(port or 465))
        if a.utilisateur:
            data["username"] = a.utilisateur
        if a.securite:
            data["imap_security"] = data["smtp_security"] = a.securite
        data["auth"] = "password"
        aid = ctx.db.save_account(data)
        ctx.set_password(aid, os.environ.get("EFFACEUR_MAIL_PASSWORD") or getpass.getpass("Mot de passe du compte : "))
        ok, msg = ctx.test_account(ctx.db.account(aid))
        print(f"Compte #{aid} ajouté. {msg}")
    elif a.cmd == "comptes":
        for acc in ctx.db.accounts():
            print(f"#{acc['id']:<3} {acc['label']:<35} {acc['imap_host']}:{acc['imap_port']}  auth={acc['auth']}")
    elif a.cmd == "analyser":
        reps = [scanner.scan_account(ctx, a.compte, progress=_progress)] if a.compte else scanner.scan_all(ctx, _progress)
        for r in reps:
            print(f"Compte #{r.account_id} : {r.new_messages} nouveaux, {r.total} en cache, {len(r.errors)} erreur(s)")
            for e in r.errors:
                print("  !", e)
    elif a.cmd == "stats":
        o = cleanup.overview(ctx)
        print(f"{o['messages']} messages ({cleanup.human_size(o['size'])}) · {o['senders']} expéditeurs · "
              f"{o['newsletters']} newsletters · {o['unread']} non lus · {o['duplicates']} doublons")
        print("Demandes RGPD :", gdpr.stats(ctx))
    elif a.cmd == "expediteurs":
        for r in cleanup.top_senders(ctx, limit=a.n, by=a.tri):
            print(f"{r['n']:>6}  {cleanup.human_size(r['s'] or 0):>9}  {r['from_addr']:<45} {'[news]' if r['list_unsub'] else ''}")
    elif a.cmd == "nettoyer":
        c = _criteria(a)
        rows = cleanup.select(ctx, c)
        print(f"Critères : {c.describe()} → {len(rows)} message(s)")
        res = cleanup.apply(ctx, rows, a.action, a.cible, dry_run=not a.appliquer, progress=_progress)
        print(("SIMULATION : " if res.dry_run else "") + f"{res.affected} message(s) — {cleanup.ACTIONS[a.action]}")
        for d in res.details:
            print("  ", d)
        for e in res.errors:
            print("  !", e)
    elif a.cmd == "vider":
        res = cleanup.empty_folder(ctx, a.compte, a.type, dry_run=not a.appliquer)
        print(("SIMULATION : " if res.dry_run else "") + f"{res.affected} message(s) supprimé(s) définitivement")
    elif a.cmd == "desabonner":
        for r in unsubscribe.newsletter_candidates(ctx):
            if r["n"] < a.min or r["unsub_status"] == "ok":
                continue
            if not a.appliquer:
                print(f"[simulation] {r['from_addr']} ({r['n']} mails) via {'one-click' if r['one_click'] else r['list_unsub'][:60]}")
                continue
            res = unsubscribe.unsubscribe(ctx, r["account_id"], r["from_addr"], r["list_unsub"], bool(r["one_click"]))
            print(f"{res.status:<7} {res.method:<9} {r['from_addr']}  {res.target[:70]}")
    elif a.cmd == "regles":
        for name, res in cleanup.run_rules(ctx, dry_run=not a.appliquer):
            print(f"{name} : {res.affected} message(s){' (simulation)' if res.dry_run else ''}")
    elif a.cmd == "courtiers":
        ids = [b["id"] for b in catalog.filter_brokers(a.pays, a.region, with_email_only=False)]
        created, skipped = gdpr.create_many(ctx, "broker", ids, a.compte)
        print(f"{created} demande(s) créée(s), {skipped} déjà en cours.")
    elif a.cmd == "envoyer":
        if not gdpr.profile_ready(gdpr.get_profile(ctx)):
            sys.exit("Profil RGPD incomplet : `effaceur-cli profil --nom ... --email ...`")
        rep = gdpr.send_pending(ctx, a.compte, limit=a.max, progress=_progress)
        print(f"{rep.sent} envoyée(s), {rep.failed} échec(s)")
        for e in rep.errors[:20]:
            print("  !", e)
    elif a.cmd == "reponses":
        n = gdpr.check_replies(ctx, progress=_progress)
        late = gdpr.refresh_deadlines(ctx)
        print(f"{n} réponse(s) analysée(s), {late} demande(s) passée(s) en retard.")
    elif a.cmd == "decouverte":
        for d in discovery.discover(ctx)[:60]:
            tag = "COURTIER" if d["broker"] else ("compte" if d["account_likely"] else "")
            who = (d["broker"] or d["company"] or {}).get("name", "")
            print(f"{d['messages']:>5}  {d['domain']:<32} {tag:<9} {who}")
    elif a.cmd == "preuves":
        print(evidence.export_html(ctx))
    elif a.cmd == "profil":
        prof = gdpr.get_profile(ctx)
        mapping = {"nom": "full_name", "email": "email", "telephone": "phone", "adresse": "address",
                   "cp": "postal_code", "ville": "city", "pays": "country", "autres_emails": "other_emails"}
        for k, v in mapping.items():
            if getattr(a, k, None):
                prof[v] = getattr(a, k)
        gdpr.save_profile(ctx, prof)
        print(prof)


if __name__ == "__main__":
    main()
