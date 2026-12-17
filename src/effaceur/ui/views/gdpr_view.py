from __future__ import annotations

import flet as ft

from effaceur.core import catalog, discovery, evidence, gdpr, scanner, templates

from .. import widgets as w
from . import View

REGIONS = [("eu", "Europe"), ("global", "International"), ("us", "États-Unis")]


class GdprView(View):
    def build(self) -> ft.Control:
        self.brokers_tab = BrokersTab(self)
        self.tracking_tab = TrackingTab(self)
        self.discovery_tab = DiscoveryTab(self)
        self.proof_tab = ProofTab(self)
        self.subtabs = [self.brokers_tab, self.tracking_tab, self.discovery_tab, self.proof_tab]
        self.current = 0
        self.tabs = ft.Tabs(length=4, selected_index=0, expand=True, on_change=self._on_tab, content=ft.Column(
            expand=True, controls=[
                ft.TabBar(scrollable=True, tabs=[ft.Tab(label=t) for t in
                                                 ("Courtiers", "Suivi des demandes", "Découverte", "Preuves & CNIL")]),
                ft.TabBarView(expand=True, controls=[t.control for t in self.subtabs])]))
        return ft.Column([w.title("Courtiers & RGPD", "Demandes d'effacement (art. 17) et d'opposition (art. 21), "
                                                       "suivi des délais, relances et plainte CNIL"),
                          self.tabs], expand=True, spacing=8)

    def _on_tab(self, e) -> None:
        self.current = int(e.control.selected_index)
        self.subtabs[self.current].refresh()

    def refresh(self) -> None:
        self.subtabs[self.current].refresh()

    # --- commun -----------------------------------------------------------
    def sender_account(self) -> int | None:
        aid = self.ctx.db.get_setting("requests_account")
        if aid and self.ctx.db.account(int(aid)):
            return int(aid)
        accts = self.ctx.db.accounts()
        return accts[0]["id"] if accts else None

    def check_ready(self) -> bool:
        if not gdpr.profile_ready(gdpr.get_profile(self.ctx)):
            self.app.snack("Complète d'abord ton profil RGPD (Réglages).", error=True)
            self.app.navigate(4)
            return False
        if not self.sender_account():
            self.app.snack("Ajoute une boîte mail pour envoyer les demandes.", error=True)
            self.app.navigate(1)
            return False
        return True

    def send_pending(self, _) -> None:
        if not self.check_ready():
            return
        n = self.ctx.db.scalar("SELECT COUNT(*) FROM requests WHERE status IN ('draft','error') AND target_email<>''")
        if not n:
            self.app.snack("Aucune demande en attente d'envoi.")
            return
        delay = float(self.ctx.db.get_setting("send_delay", 3) or 3)
        acct = self.ctx.db.account(self.sender_account())

        def go():
            self.app.run_task("Envoi des demandes", lambda p, c: gdpr.send_pending(
                self.ctx, acct["id"], limit=int(self.ctx.db.get_setting("daily_limit", 150) or 150), delay=delay,
                progress=p, cancel=c),
                lambda r: self.app.snack(f"{r.sent} demande(s) envoyée(s), {r.failed} échec(s)"
                                         + (f" : {r.errors[0]}" if r.errors else ""), error=bool(r.failed)))
        self.app.confirm("Envoyer les demandes ?",
                         f"{n} demande(s) vont partir depuis {acct['email']}, une toutes les {delay:g} s. "
                         "Les réponses arriveront dans cette boîte : vérifie-les avec « Vérifier les réponses ».",
                         go, "Envoyer")


class _Tab:
    def __init__(self, parent: GdprView):
        self.p, self.ctx, self.app = parent, parent.ctx, parent.app
        self.control = ft.Container(padding=ft.Padding.only(top=10), content=self.build(), expand=True)

    def build(self) -> ft.Control:
        raise NotImplementedError

    def refresh(self) -> None:
        pass

    def _upd(self) -> None:
        try:
            self.control.update()
        except Exception:
            pass


class BrokersTab(_Tab):
    def build(self) -> ft.Control:
        self.search = ft.TextField(label="Rechercher un courtier", prefix_icon=ft.Icons.SEARCH, dense=True, width=240,
                                   on_submit=lambda e: self.refresh())
        self.region_boxes = {k: ft.Checkbox(label=l, value=k != "us", on_change=lambda e: self.refresh())
                             for k, l in REGIONS}
        self.hide_done = ft.Checkbox(label="Masquer ceux déjà traités", value=True, on_change=lambda e: self.refresh())
        self.list = w.SelectableList(self._line, key=lambda r: r["id"], empty_text="Aucun courtier pour ces filtres.")
        return ft.Column([
            ft.Text("Catalogue de courtiers en données (liste delistd + ajouts français). Les courtiers américains "
                    "détiennent aussi souvent des données d'Européens : coche « États-Unis » pour les inclure.",
                    size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([self.search, *self.region_boxes.values(), self.hide_done], wrap=True, spacing=8),
            ft.Row([ft.FilledButton(content="Créer les demandes pour la sélection", icon=ft.Icons.NOTE_ADD,
                                    on_click=self.create),
                    ft.OutlinedButton(content="Envoyer les demandes en attente", icon=ft.Icons.SEND,
                                      on_click=self.p.send_pending)], wrap=True, spacing=8),
            self.list], expand=True, spacing=8)

    def _line(self, b: dict) -> ft.Control:
        st = b.get("_status")
        tags = [w.badge({"eu": "UE", "global": "International", "us": "US"}.get(b.get("region"), b.get("region", "")))]
        if not b.get("email"):
            tags.append(w.badge("formulaire web", ft.Colors.ORANGE_100, ft.Colors.ORANGE_900))
        if st:
            tags.append(w.status_badge(st, gdpr.STATUSES.get(st, st)))
        sub = b.get("email") or b.get("opt_out_url") or b.get("domain", "")
        return ft.Column([ft.Row([ft.Text(b["name"], weight=ft.FontWeight.W_600, expand=True, max_lines=1,
                                          overflow=ft.TextOverflow.ELLIPSIS), *tags], spacing=4),
                          ft.Text(sub, size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1,
                                  overflow=ft.TextOverflow.ELLIPSIS)], spacing=1)

    def refresh(self) -> None:
        country = (self.ctx.db.get_setting("country_code", "FR") or "FR").upper()
        regions = [k for k, box in self.region_boxes.items() if box.value]
        rows = catalog.filter_brokers(country, regions, self.search.value or "")
        status = {r["target_id"]: r["status"] for r in self.ctx.db.query(
            "SELECT target_id, status FROM requests WHERE kind='broker' ORDER BY id")}
        out = []
        for b in rows:
            b = dict(b, _status=status.get(b["id"], ""))
            if self.hide_done.value and b["_status"]:
                continue
            out.append(b)
        self.list.set_rows(out)
        self._upd()

    def create(self, _) -> None:
        sel = self.list.selected_rows()
        if not sel:
            self.app.snack("Coche des courtiers (ou « Tout »).")
            return
        if not self.p.check_ready():
            return
        created, skipped = gdpr.create_many(self.ctx, "broker", [b["id"] for b in sel], self.p.sender_account())
        self.app.snack(f"{created} demande(s) créée(s), {skipped} déjà en cours. Envoie-les quand tu veux.")
        self.refresh()


class TrackingTab(_Tab):
    FILTERS = [("active", "À suivre"), ("action", "Action requise"), ("overdue", "En retard"), ("draft", "Brouillons"),
               ("final", "Terminées"), ("all", "Toutes")]

    def build(self) -> ft.Control:
        self.filter = w.dd("Afficher", self.FILTERS, "active", on_select=lambda e: self.refresh(), width=200)
        self.summary = ft.Text("")
        self.list = ft.ListView(expand=True, spacing=6)
        return ft.Column([
            ft.Row([self.filter, ft.OutlinedButton(content="Vérifier les réponses", icon=ft.Icons.MARK_EMAIL_UNREAD,
                                                   on_click=self.check),
                    ft.OutlinedButton(content="Envoyer les brouillons", icon=ft.Icons.SEND, on_click=self.p.send_pending),
                    self.summary], wrap=True, spacing=8),
            self.list], expand=True, spacing=8)

    def refresh(self) -> None:
        gdpr.refresh_deadlines(self.ctx)
        f = self.filter.value or "active"
        where = {
            "active": "status IN ('sent','followed_up','replied','confirm_needed','info_needed','form_needed','manual','overdue','error')",
            "action": "status IN ('confirm_needed','info_needed','form_needed','manual','refused','error')",
            "overdue": "status='overdue'", "draft": "status='draft'",
            "final": "status IN ('done','no_data','complaint')", "all": "1=1"}[f]
        rows = self.ctx.db.query(f"SELECT * FROM requests WHERE {where} ORDER BY COALESCE(due_at, created_at) LIMIT 500")
        s = gdpr.stats(self.ctx)
        self.summary.value = f"{s.get('total', 0)} demandes · {s.get('overdue', 0)} en retard"
        self.list.controls = [self._card(r) for r in rows] or [w.empty("Rien ici pour l'instant.", ft.Icons.GAVEL)]
        self._upd()

    def _card(self, r: dict) -> ft.Control:
        due = f" · échéance {w.fmt_date(r['due_at'])}" if r["due_at"] else ""
        sent = f"envoyée le {w.fmt_date(r['sent_at'])}" if r["sent_at"] else "pas encore envoyée"
        buttons: list[ft.Control] = [ft.IconButton(ft.Icons.VISIBILITY, tooltip="Voir / modifier le texte",
                                                   on_click=lambda e: self.view_text(r))]
        if r["status"] in ("draft", "error") and r["target_email"]:
            buttons.append(ft.IconButton(ft.Icons.SEND, tooltip="Envoyer maintenant", on_click=lambda e: self.send_one(r)))
        if r["status"] == "overdue":
            buttons.append(ft.TextButton(content="Relancer", icon=ft.Icons.REPLAY, on_click=lambda e: self.follow_up(r)))
            buttons.append(ft.TextButton(content="Plainte CNIL", icon=ft.Icons.BALANCE, on_click=lambda e: self.complaint(r)))
        if r["status"] in ("form_needed", "manual", "confirm_needed", "info_needed") or not r["target_email"]:
            url = (r["notes"] or "").split("Formulaire : ", 1)[-1].split()[0] if "Formulaire : " in (r["notes"] or "") else ""
            if url:
                buttons.append(ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip="Ouvrir le formulaire",
                                             on_click=lambda e, u=url: self.app.open_url(u)))
            buttons.append(ft.IconButton(ft.Icons.CONTENT_COPY, tooltip="Copier le texte de la demande",
                                         on_click=lambda e: self.app.copy(r["body"] or "")))
        menu = ft.PopupMenuButton(items=[
            ft.PopupMenuItem(content=gdpr.STATUSES[s], on_click=lambda e, s=s: self.set_status(r, s))
            for s in ("sent", "done", "no_data", "confirm_needed", "info_needed", "refused", "complaint")],
            tooltip="Changer le statut", icon=ft.Icons.MORE_VERT)
        replies = self.ctx.db.query("SELECT * FROM replies WHERE request_id=? ORDER BY ts DESC LIMIT 1", (r["id"],))
        rep_line = []
        if replies:
            rp = replies[0]
            rep_line = [ft.Text(f"↳ Réponse du {w.fmt_date(rp['ts'])} : {(rp['snippet'] or '')[:160]}", size=12,
                                italic=True, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)]
        return ft.Card(content=ft.Container(padding=10, content=ft.Column([
            ft.Row([ft.Text(r["target_name"], weight=ft.FontWeight.BOLD, expand=True, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    w.status_badge(r["status"], gdpr.STATUSES.get(r["status"], r["status"]))]),
            ft.Text(f"{r['target_email'] or 'formulaire / courrier'} · {sent}{due}", size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT),
            *rep_line,
            ft.Row([*buttons, menu], spacing=0, wrap=True),
        ], spacing=4)))

    def set_status(self, r: dict, status: str) -> None:
        gdpr.mark(self.ctx, r["id"], status)
        self.refresh()

    def view_text(self, r: dict) -> None:
        subj = ft.TextField(label="Objet", value=r["subject"] or "")
        body = ft.TextField(label="Texte", value=r["body"] or "", multiline=True, min_lines=10, max_lines=22)

        def save(_):
            self.ctx.db.execute("UPDATE requests SET subject=?, body=? WHERE id=?", (subj.value, body.value, r["id"]))
            self.app.page.pop_dialog()
            self.app.snack("Texte enregistré.")
        self.app.page.show_dialog(ft.AlertDialog(
            title=ft.Text(r["target_name"]), scrollable=True,
            content=ft.Container(width=620, content=ft.Column([subj, body], tight=True)),
            actions=[ft.TextButton(content="Copier", on_click=lambda e: self.app.copy(f"{subj.value}\n\n{body.value}")),
                     ft.TextButton(content="Fermer", on_click=lambda e: self.app.page.pop_dialog()),
                     ft.FilledButton(content="Enregistrer", on_click=save)]))

    def send_one(self, r: dict) -> None:
        if not self.p.check_ready():
            return
        self.app.run_task(f"Envoi à {r['target_name']}",
                          lambda p, c: gdpr.send_request(self.ctx, r["id"], self.p.sender_account()),
                          lambda _: self.app.snack("Demande envoyée."))

    def follow_up(self, r: dict) -> None:
        if not r["target_email"]:
            self.app.snack("Pas d'adresse email : relance via le formulaire de l'organisme.")
            return

        def go():
            gdpr.prepare_followup(self.ctx, r["id"])
            self.app.run_task("Relance", lambda p, c: gdpr.send_request(self.ctx, r["id"], self.p.sender_account()),
                              lambda _: self.app.snack("Relance envoyée (nouveau délai : 15 jours)."))
        self.app.confirm("Relancer ?", f"Une relance citant ta demande du {w.fmt_date(r['sent_at'])} va être envoyée "
                                       f"à {r['target_email']}.", go, "Relancer")

    def complaint(self, r: dict) -> None:
        text = templates.cnil_complaint(gdpr.get_profile(self.ctx), r["target_name"], r["sent_at"] or 0,
                                        r["sent_at"] if r["resend_count"] else None)
        self.app.info("Plainte auprès de la CNIL", ft.Column([
            ft.Text("1. Exporte le dossier de preuves (onglet « Preuves & CNIL »).\n"
                    "2. Dépose la plainte en ligne et colle ce texte :"),
            ft.Text(text, selectable=True, size=13),
        ], tight=True), actions=[
            ft.TextButton(content="Copier le texte", on_click=lambda e: self.app.copy(text)),
            ft.TextButton(content="Ouvrir cnil.fr/plaintes", on_click=lambda e: self.app.open_url("https://www.cnil.fr/fr/plaintes")),
            ft.TextButton(content="Marquer « plainte déposée »", on_click=lambda e: (self.app.page.pop_dialog(),
                                                                                    self.set_status(r, "complaint")))])

    def check(self, _) -> None:
        def job(progress, cancel):
            scanner.scan_all(self.ctx, progress, cancel)
            return gdpr.check_replies(self.ctx, progress=progress), gdpr.refresh_deadlines(self.ctx)
        self.app.run_task("Vérification des réponses", job,
                          lambda r: self.app.snack(f"{r[0]} nouvelle(s) réponse(s), {r[1]} demande(s) en retard"))


class DiscoveryTab(_Tab):
    def build(self) -> ft.Control:
        self.only = w.dd("Afficher", [("match", "Organismes identifiés"), ("account", "Comptes probables"),
                                      ("broker", "Courtiers"), ("all", "Tous les expéditeurs")], "match",
                         on_select=lambda e: self.refresh(), width=230)
        self.list = w.SelectableList(self._line, key=lambda r: r["domain"],
                                     empty_text="Rien à afficher : analyse d'abord tes boîtes.")
        return ft.Column([
            ft.Text("Qui détient tes données ? Les expéditeurs de tes mails sont rapprochés d'un annuaire de plus de "
                    "2 000 organismes (contacts RGPD de datarequests.org) et des courtiers. Les mails de bienvenue, "
                    "commandes, mots de passe… signalent un compte que tu peux faire supprimer.",
                    size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([self.only, ft.FilledButton(content="Demander la suppression (sélection)", icon=ft.Icons.DELETE_FOREVER,
                                               on_click=self.create)], wrap=True, spacing=8),
            self.list], expand=True, spacing=8)

    def _line(self, d: dict) -> ft.Control:
        who = (d["broker"] or d["company"] or {}).get("name") or d["display"]
        tags = []
        if d["broker"]:
            tags.append(w.badge("courtier", ft.Colors.RED_100, ft.Colors.RED_900))
        if d["account_likely"]:
            tags.append(w.badge("compte probable", ft.Colors.AMBER_100, ft.Colors.AMBER_900))
        if d["newsletter"]:
            tags.append(w.badge("newsletter"))
        if d["request_status"]:
            tags.append(w.status_badge(d["request_status"], gdpr.STATUSES.get(d["request_status"], "")))
        contact = (d["broker"] or d["company"] or {}).get("email") or ""
        return ft.Column([
            ft.Row([ft.Text(who, weight=ft.FontWeight.W_600, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"{d['messages']} mails", size=12)]),
            ft.Text(f"{d['domain']}" + (f" · contact RGPD : {contact}" if contact else " · pas de contact connu"),
                    size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ft.Row(tags, spacing=4, wrap=True)], spacing=1)

    def refresh(self) -> None:
        rows = discovery.discover(self.ctx)
        f = self.only.value or "match"
        if f == "match":
            rows = [r for r in rows if r["kind"]]
        elif f == "account":
            rows = [r for r in rows if r["account_likely"]]
        elif f == "broker":
            rows = [r for r in rows if r["broker"]]
        self.list.set_rows(rows[:600])
        self._upd()

    def create(self, _) -> None:
        sel = [r for r in self.list.selected_rows() if r["kind"]]
        if not sel:
            self.app.snack("Sélectionne des organismes identifiés (les autres n'ont pas de contact connu).")
            return
        if not self.p.check_ready():
            return
        created = skipped = 0
        for r in sel:
            if gdpr.create_request(self.ctx, r["kind"], r["target_id"], self.p.sender_account()):
                created += 1
            else:
                skipped += 1
        self.app.snack(f"{created} demande(s) créée(s), {skipped} déjà en cours. Voir « Suivi des demandes ».")
        self.refresh()


class ProofTab(_Tab):
    def build(self) -> ft.Control:
        return ft.Column([
            ft.Text("Dossier de preuves", weight=ft.FontWeight.BOLD),
            ft.Text("Récapitulatif horodaté de chaque demande (texte envoyé, Message-ID, réponses, retards) et texte de "
                    "plainte prêt à l'emploi. Ouvre le fichier HTML dans un navigateur et imprime-le en PDF.", size=13),
            ft.Row([ft.FilledButton(content="Exporter le dossier complet (HTML)", icon=ft.Icons.DOWNLOAD,
                                    on_click=lambda e: self.export(False)),
                    ft.OutlinedButton(content="Seulement les retards", icon=ft.Icons.WARNING_AMBER,
                                      on_click=lambda e: self.export(True)),
                    ft.OutlinedButton(content="Tableau CSV", icon=ft.Icons.TABLE_CHART, on_click=self.csv)], wrap=True),
            ft.Divider(),
            ft.Text("Porter plainte", weight=ft.FontWeight.BOLD),
            ft.Text("Sans réponse satisfaisante un mois après ta demande (et après relance), tu peux saisir la CNIL "
                    "gratuitement en ligne. Le bouton « Plainte CNIL » de chaque demande en retard prépare le texte.",
                    size=13),
            ft.TextButton(content="cnil.fr/plaintes", icon=ft.Icons.OPEN_IN_NEW,
                          on_click=lambda e: self.app.open_url("https://www.cnil.fr/fr/plaintes")),
            ft.Divider(),
            ft.Text("À faire aussi (hors courriel)", weight=ft.FontWeight.BOLD),
            ft.Text("• Bloctel (démarchage téléphonique) : bloctel.gouv.fr\n"
                    "• Opérateur : opposition annuaire / liste anti-prospection dans ton espace client\n"
                    "• Google : outil « Résultats qui vous concernent »\n"
                    "• Autocollant « Stop Pub » pour les prospectus", size=13, selectable=True),
            ft.Row([ft.TextButton(content="Bloctel", icon=ft.Icons.OPEN_IN_NEW,
                                  on_click=lambda e: self.app.open_url("https://www.bloctel.gouv.fr/")),
                    ft.TextButton(content="Google – Résultats qui vous concernent", icon=ft.Icons.OPEN_IN_NEW,
                                  on_click=lambda e: self.app.open_url("https://myactivity.google.com/results-about-you"))],
                   wrap=True),
        ], scroll=ft.ScrollMode.AUTO, spacing=10)

    def export(self, only_overdue: bool) -> None:
        path = evidence.export_html(self.ctx, only_overdue=only_overdue)
        self.app.save_file(path)

    def csv(self, _) -> None:
        self.app.save_file(evidence.export_csv(self.ctx))
