from __future__ import annotations

import flet as ft

from effaceur.core import cleanup, gdpr, scanner
from effaceur.core.cleanup import human_size

from .. import widgets as w
from . import View


class DashboardView(View):
    def build(self) -> ft.Control:
        self.stats = ft.ResponsiveRow(spacing=10, run_spacing=10)
        self.req_stats = ft.ResponsiveRow(spacing=10, run_spacing=10)
        self.steps = ft.Column(spacing=6)
        self.actions = ft.Row(wrap=True, spacing=8, run_spacing=8, controls=[
            ft.FilledButton(content="Analyser toutes les boîtes", icon=ft.Icons.SYNC, on_click=self.scan_all),
            ft.OutlinedButton(content="Vérifier les réponses RGPD", icon=ft.Icons.MARK_EMAIL_UNREAD,
                              on_click=self.check_replies),
            ft.OutlinedButton(content="Exécuter les règles", icon=ft.Icons.RULE, on_click=self.run_rules),
            ft.OutlinedButton(content="Envoyer les demandes en attente", icon=ft.Icons.SEND,
                              on_click=lambda e: self.app.views[3].send_pending(None)),
        ])
        return ft.Column([
            w.title("Tableau de bord", "Vue d'ensemble de tes boîtes et de tes demandes d'effacement"),
            self.actions,
            ft.Text("Tes boîtes mail", weight=ft.FontWeight.BOLD), self.stats,
            ft.Text("Demandes d'effacement", weight=ft.FontWeight.BOLD), self.req_stats,
            ft.Text("Prochaines étapes", weight=ft.FontWeight.BOLD), self.steps,
        ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=14)

    def refresh(self) -> None:
        o = cleanup.overview(self.ctx)
        self.stats.controls = [
            w.stat_card("Comptes", o["accounts"], ft.Icons.ALTERNATE_EMAIL),
            w.stat_card("Messages analysés", f"{o['messages']:,}".replace(",", " "), ft.Icons.MAIL_OUTLINE,
                        hint=human_size(o["size"])),
            w.stat_card("Newsletters", o["newsletters"], ft.Icons.UNSUBSCRIBE, ft.Colors.ORANGE),
            w.stat_card("Doublons", o["duplicates"], ft.Icons.COPY_ALL, ft.Colors.PURPLE),
            w.stat_card("Non lus", o["unread"], ft.Icons.MARK_EMAIL_UNREAD, ft.Colors.BLUE),
            w.stat_card("Expéditeurs", o["senders"], ft.Icons.PEOPLE_OUTLINE, ft.Colors.INDIGO),
        ]
        gdpr.refresh_deadlines(self.ctx)
        s = gdpr.stats(self.ctx)
        waiting = sum(s.get(k, 0) for k in ("sent", "followed_up", "replied"))
        action = sum(s.get(k, 0) for k in ("confirm_needed", "info_needed", "form_needed", "manual"))
        self.req_stats.controls = [
            w.stat_card("Demandes créées", s.get("total", 0), ft.Icons.GAVEL),
            w.stat_card("En attente de réponse", waiting, ft.Icons.HOURGLASS_TOP, ft.Colors.BLUE),
            w.stat_card("Action requise", action, ft.Icons.TOUCH_APP, ft.Colors.AMBER),
            w.stat_card("En retard (> 1 mois)", s.get("overdue", 0), ft.Icons.WARNING_AMBER, ft.Colors.RED),
            w.stat_card("Effacées / aucune donnée", s.get("done", 0) + s.get("no_data", 0), ft.Icons.TASK_ALT,
                        ft.Colors.GREEN),
            w.stat_card("Brouillons à envoyer", s.get("draft", 0), ft.Icons.DRAFTS, ft.Colors.GREY),
        ]
        prof = gdpr.get_profile(self.ctx)
        has_acct = o["accounts"] > 0
        steps = [
            (has_acct, "Ajouter au moins une boîte mail", 1),
            (gdpr.profile_ready(prof), "Compléter ton profil RGPD (nom, email, adresse)", 4),
            (o["messages"] > 0, "Analyser tes boîtes pour repérer newsletters, doublons et gros mails", 1),
            (s.get("total", 0) > 0, "Créer les demandes d'effacement auprès des courtiers", 3),
            (s.get("draft", 0) == 0 and s.get("total", 0) > 0, "Envoyer les demandes en attente", 3),
        ]
        self.steps.controls = [
            ft.ListTile(
                leading=ft.Icon(ft.Icons.CHECK_CIRCLE if done else ft.Icons.RADIO_BUTTON_UNCHECKED,
                                color=ft.Colors.GREEN if done else ft.Colors.OUTLINE),
                title=ft.Text(text, color=ft.Colors.ON_SURFACE_VARIANT if done else None),
                trailing=None if done else ft.Icon(ft.Icons.CHEVRON_RIGHT),
                on_click=None if done else (lambda e, i=idx: self.app.navigate(i)), dense=True)
            for done, text, idx in steps]
        self.update()

    # --- actions ---------------------------------------------------------
    def scan_all(self, _) -> None:
        if not self.ctx.db.accounts():
            self.app.snack("Ajoute d'abord une boîte mail.")
            self.app.navigate(1)
            return

        def job(progress, cancel):
            return scanner.scan_all(self.ctx, progress, cancel)

        def done(reports):
            new = sum(r.new_messages for r in reports)
            errs = [e for r in reports for e in r.errors]
            self.app.snack(f"Analyse terminée : {new} nouveaux messages" + (f", {len(errs)} erreur(s)" if errs else ""),
                           error=bool(errs))
        self.app.run_task("Analyse des boîtes", job, done)

    def check_replies(self, _) -> None:
        def job(progress, cancel):
            scanner.scan_all(self.ctx, progress, cancel)
            n = gdpr.check_replies(self.ctx, progress=progress)
            late = gdpr.refresh_deadlines(self.ctx)
            return n, late
        self.app.run_task("Recherche des réponses", job,
                          lambda r: self.app.snack(f"{r[0]} réponse(s) trouvée(s), {r[1]} demande(s) en retard"))

    def run_rules(self, _) -> None:
        rules = [r for r in cleanup.list_rules(self.ctx) if r["enabled"]]
        if not rules:
            self.app.snack("Aucune règle active. Crée-en dans Ménage > Règles.")
            return

        def job(progress, cancel):
            return cleanup.run_rules(self.ctx)
        self.app.run_task("Exécution des règles", job,
                          lambda out: self.app.snack(f"{sum(r.affected for _, r in out)} message(s) traité(s) "
                                                     f"par {len(out)} règle(s)"))
