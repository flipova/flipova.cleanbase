from __future__ import annotations

import flet as ft

from effaceur.core import cleanup, unsubscribe
from effaceur.core.cleanup import ACTIONS, Criteria, human_size

from .. import widgets as w
from . import View

BULK_ACTIONS = [(k, v) for k, v in ACTIONS.items()]


class CleanupView(View):
    def build(self) -> ft.Control:
        self.tabs_titles = ["Expéditeurs", "Newsletters", "Doublons", "Gros mails", "Recherche", "Règles", "Dossiers"]
        self.senders_tab = SendersTab(self)
        self.news_tab = NewslettersTab(self)
        self.dup_tab = DuplicatesTab(self)
        self.big_tab = BigTab(self)
        self.search_tab = SearchTab(self)
        self.rules_tab = RulesTab(self)
        self.folders_tab = FoldersTab(self)
        self.subtabs = [self.senders_tab, self.news_tab, self.dup_tab, self.big_tab, self.search_tab,
                        self.rules_tab, self.folders_tab]
        self.current = 0
        self.tabs = ft.Tabs(
            length=len(self.subtabs), selected_index=0, on_change=self._on_tab, expand=True,
            content=ft.Column(expand=True, controls=[
                ft.TabBar(scrollable=True, tabs=[ft.Tab(label=t) for t in self.tabs_titles]),
                ft.TabBarView(expand=True, controls=[t.control for t in self.subtabs]),
            ]))
        return ft.Column([w.title("Ménage", "Analyse d'abord tes boîtes, puis trie, désabonne, supprime en masse."),
                          self.tabs], expand=True, spacing=8)

    def _on_tab(self, e) -> None:
        self.current = int(e.control.selected_index)
        self.subtabs[self.current].refresh()

    def refresh(self) -> None:
        self.subtabs[self.current].refresh()

    # --- action groupée commune ---------------------------------------------
    def act(self, rows: list[dict], action: str, target: str = "", rule_criteria: Criteria | None = None,
            label: str = "") -> None:
        if not rows:
            self.app.snack("Aucun message sélectionné.")
            return
        size = sum(r.get("size") or 0 for r in rows)
        sim = ft.Checkbox(label="Simulation (ne rien modifier)", value=False)
        mk_rule = ft.Checkbox(label="Faire pareil automatiquement pour les futurs mails (règle)", value=False,
                              visible=rule_criteria is not None and action in ("trash", "archive", "read", "spam", "move"))
        extra = ft.Column([sim, mk_rule], tight=True)
        danger = action == "delete"
        text = (f"{ACTIONS[action]} : {len(rows)} message(s), {human_size(size)}"
                + (f" vers « {target} »" if target else "") + ".")
        if danger:
            text += "\nSuppression définitive : impossible à annuler."
        elif action == "trash":
            text += "\nLes messages vont dans la corbeille de chaque compte (récupérables jusqu'à son vidage)."

        def go():
            if mk_rule.value and rule_criteria is not None:
                cleanup.save_rule(self.ctx, label or rule_criteria.describe(), rule_criteria, action, target)

            def job(progress, cancel):
                return cleanup.apply(self.ctx, rows, action, target, dry_run=bool(sim.value), progress=progress)

            def done(res):
                msg = ("Simulation : " if res.dry_run else "") + f"{res.affected} message(s) traité(s)"
                if res.errors:
                    msg += " — erreurs : " + "; ".join(res.errors[:3])
                self.app.snack(msg, error=bool(res.errors))
            self.app.run_task(ACTIONS[action], job, done)
        self.app.confirm("Confirmer l'action", text, go, ACTIONS[action], danger=danger, extra=extra)

    def action_bar(self, get_rows, rule_criteria=None, extra: list[ft.Control] | None = None) -> ft.Control:
        action = w.dd("Action", BULK_ACTIONS, "trash", width=240)
        target = ft.TextField(label="Dossier", width=180, dense=True, visible=False)

        def on_action(_):
            target.visible = action.value == "move"
            target.update()
        action.on_select = on_action

        def run(_):
            rc = rule_criteria() if callable(rule_criteria) else rule_criteria
            self.act(get_rows(), action.value, (target.value or "").strip(), rc)
        return ft.Row([action, target, ft.FilledButton(content="Appliquer", icon=ft.Icons.PLAY_ARROW, on_click=run),
                       *(extra or [])], wrap=True, spacing=8, run_spacing=8)


class _Tab:
    def __init__(self, parent: CleanupView):
        self.p = parent
        self.ctx = parent.ctx
        self.app = parent.app
        self.control = ft.Container(padding=ft.Padding.only(top=10), content=self.build(), expand=True)

    def build(self) -> ft.Control:
        raise NotImplementedError

    def refresh(self) -> None:
        pass

    def account_filter(self, on_select) -> ft.Dropdown:
        opts = [("0", "Tous les comptes")] + [(str(a["id"]), a["label"]) for a in self.ctx.db.accounts()]
        return w.dd("Compte", opts, "0", on_select=on_select, width=220)

    def _accounts(self, dd: ft.Dropdown) -> list[int] | None:
        return [int(dd.value)] if dd.value and dd.value != "0" else None


class SendersTab(_Tab):
    def build(self) -> ft.Control:
        self.search = ft.TextField(label="Rechercher", prefix_icon=ft.Icons.SEARCH, dense=True, width=240,
                                   on_submit=lambda e: self.refresh())
        self.sort = w.dd("Trier par", [("count", "Nombre"), ("size", "Taille"), ("recent", "Récents")], "count",
                         on_select=lambda e: self.refresh(), width=160)
        self.acct = ft.Dropdown(label="Compte", dense=True, width=220, options=[], value="0",
                                on_select=lambda e: self.refresh())
        self.news = ft.Checkbox(label="Newsletters seulement", on_change=lambda e: self.refresh())
        self.list = w.SelectableList(w.sender_line, key=lambda r: r["from_addr"],
                                     empty_text="Aucun expéditeur : lance une analyse depuis l'accueil.")
        unsub = ft.OutlinedButton(content="Se désabonner", icon=ft.Icons.UNSUBSCRIBE, on_click=self.unsub)
        return ft.Column([
            ft.Row([self.search, self.sort, self.acct, self.news], wrap=True, spacing=8, run_spacing=8),
            self.p.action_bar(self.rows, self.criteria, [unsub]),
            self.list,
        ], expand=True, spacing=8)

    def criteria(self) -> Criteria:
        return Criteria(senders=[r["from_addr"] for r in self.list.selected_rows()],
                        account_ids=self._accounts(self.acct) or [])

    def rows(self) -> list[dict]:
        c = self.criteria()
        return cleanup.select(self.ctx, c) if c.senders else []

    def refresh(self) -> None:
        self.acct.options = [ft.DropdownOption(key="0", text="Tous les comptes")] + \
            [ft.DropdownOption(key=str(a["id"]), text=a["label"]) for a in self.ctx.db.accounts()]
        rows = cleanup.top_senders(self.ctx, self._accounts(self.acct), limit=400, search=self.search.value or "",
                                   newsletters_only=bool(self.news.value), by=self.sort.value or "count")
        self.list.set_rows(rows)
        try:
            self.control.update()
        except Exception:
            pass

    def unsub(self, _) -> None:
        self.p.news_tab.unsubscribe_senders({r["from_addr"] for r in self.list.selected_rows()})


class NewslettersTab(_Tab):
    def build(self) -> ft.Control:
        self.list = w.SelectableList(self._line, key=lambda r: (r["from_addr"], r["account_id"]),
                                     empty_text="Aucune newsletter détectée (en-tête List-Unsubscribe).")
        self.also_trash = ft.Checkbox(label="Mettre aussi leurs anciens mails à la corbeille", value=True)
        self.also_rule = ft.Checkbox(label="Créer une règle pour jeter les suivants", value=True)
        return ft.Column([
            ft.Text("Désabonnement automatique quand l'expéditeur le permet (one-click), sinon par email ; "
                    "les liens web restants s'ouvrent dans le navigateur.", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([ft.FilledButton(content="Se désabonner de la sélection", icon=ft.Icons.UNSUBSCRIBE,
                                    on_click=lambda e: self.unsubscribe_rows(self.list.selected_rows())),
                    self.also_trash, self.also_rule], wrap=True, spacing=8),
            self.list,
        ], expand=True, spacing=8)

    def _line(self, r: dict) -> ft.Control:
        tags = []
        if r["one_click"]:
            tags.append(w.badge("one-click", ft.Colors.GREEN_100, ft.Colors.GREEN_900))
        elif "mailto:" in (r["list_unsub"] or ""):
            tags.append(w.badge("par email"))
        else:
            tags.append(w.badge("lien web", ft.Colors.ORANGE_100, ft.Colors.ORANGE_900))
        if r["unsub_status"] == "ok":
            tags.append(w.badge("désabonné", ft.Colors.BLUE_100, ft.Colors.BLUE_900))
        if r["still_sending"]:
            tags.append(w.badge("écrit encore !", ft.Colors.RED_100, ft.Colors.RED_900))
        line = w.sender_line(r)
        return ft.Column([line, ft.Row(tags, spacing=4)], spacing=2)

    def refresh(self) -> None:
        self.list.set_rows(unsubscribe.newsletter_candidates(self.ctx))
        try:
            self.control.update()
        except Exception:
            pass

    def unsubscribe_senders(self, senders: set[str]) -> None:
        rows = [r for r in unsubscribe.newsletter_candidates(self.ctx) if r["from_addr"] in senders]
        if not rows:
            self.app.snack("Aucun lien de désabonnement connu pour ces expéditeurs.")
            return
        self.unsubscribe_rows(rows)

    def unsubscribe_rows(self, rows: list[dict]) -> None:
        if not rows:
            self.app.snack("Sélectionne au moins une newsletter.")
            return
        trash, rule = bool(self.also_trash.value), bool(self.also_rule.value)

        def job(progress, cancel):
            results = []
            for i, r in enumerate(rows):
                if cancel.is_set():
                    break
                progress(f"Désabonnement : {r['from_addr']}", i / len(rows))
                results.append(unsubscribe.unsubscribe(self.ctx, r["account_id"], r["from_addr"], r["list_unsub"],
                                                       bool(r["one_click"])))
            senders = [r["from_addr"] for r in rows]
            if trash:
                cleanup.apply(self.ctx, cleanup.select(self.ctx, Criteria(senders=senders)), "trash", progress=progress)
            if rule:
                cleanup.save_rule(self.ctx, f"Newsletters désabonnées ({len(senders)})", Criteria(senders=senders), "trash")
            return results

        def done(results):
            ok = sum(1 for r in results if r.status == "ok")
            manual = [r for r in results if r.status == "manual"]
            errors = [r for r in results if r.status == "error"]
            self.app.snack(f"{ok} désabonnement(s) effectué(s), {len(manual)} lien(s) à ouvrir, {len(errors)} échec(s)")
            if manual:
                self.app.info("Liens à ouvrir dans le navigateur", ft.Column([
                    ft.Text("Ces expéditeurs demandent une confirmation sur leur site :"),
                    *[ft.TextButton(content=f"{r.sender}", icon=ft.Icons.OPEN_IN_NEW,
                                    on_click=lambda e, u=r.target: self.app.open_url(u)) for r in manual]],
                    tight=True, scroll=ft.ScrollMode.AUTO))
        self.app.run_task("Désabonnement", job, done)


class DuplicatesTab(_Tab):
    def build(self) -> ft.Control:
        self.summary = ft.Text("")
        self.list = ft.ListView(expand=True, spacing=2)
        self.rows: list[dict] = []
        return ft.Column([
            ft.Text("Doublons dans un même dossier (même Message-ID). Le plus ancien exemplaire est conservé.",
                    size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([self.summary, ft.FilledButton(content="Mettre les doublons à la corbeille", icon=ft.Icons.DELETE_SWEEP,
                                                  on_click=lambda e: self.p.act(self.rows, "trash"))], wrap=True),
            self.list], expand=True, spacing=8)

    def refresh(self) -> None:
        self.rows = cleanup.duplicates(self.ctx)
        self.summary.value = f"{len(self.rows)} doublon(s), {human_size(sum(r['size'] or 0 for r in self.rows))}"
        self.list.controls = [w.message_line(r) for r in self.rows[:300]] or [w.empty("Aucun doublon. 👍")]
        try:
            self.control.update()
        except Exception:
            pass


class BigTab(_Tab):
    def build(self) -> ft.Control:
        self.min = w.dd("Taille minimale", [("512", "500 Ko"), ("1024", "1 Mo"), ("5120", "5 Mo"), ("10240", "10 Mo"),
                                            ("25600", "25 Mo")], "1024", on_select=lambda e: self.refresh(), width=180)
        self.list = w.SelectableList(w.message_line, key=lambda r: (r["account_id"], r["folder"], r["uid"]),
                                     empty_text="Aucun message de cette taille.")
        return ft.Column([ft.Row([self.min], wrap=True), self.p.action_bar(self.list.selected_rows), self.list],
                         expand=True, spacing=8)

    def refresh(self) -> None:
        self.list.set_rows(cleanup.big_messages(self.ctx, int(self.min.value or 1024)))
        try:
            self.control.update()
        except Exception:
            pass


class SearchTab(_Tab):
    def build(self) -> ft.Control:
        self.f_sender = ft.TextField(label="Expéditeurs (séparés par des virgules)", dense=True, expand=True)
        self.f_domain = ft.TextField(label="Domaines (ex. amazon.fr)", dense=True, expand=True)
        self.f_subject = ft.TextField(label="L'objet contient", dense=True, expand=True)
        self.f_older = ft.TextField(label="Plus vieux que (jours)", dense=True, width=170,
                                    keyboard_type=ft.KeyboardType.NUMBER)
        self.f_larger = ft.TextField(label="Plus gros que (Ko)", dense=True, width=170, keyboard_type=ft.KeyboardType.NUMBER)
        self.f_kind = w.dd("Dossiers", [("", "Tous"), ("inbox", "Réception"), ("junk", "Indésirables"),
                                        ("sent", "Envoyés"), ("trash", "Corbeille"), ("archive", "Archives")], "", width=170)
        self.f_news = ft.Checkbox(label="Newsletters")
        self.f_unread = ft.Checkbox(label="Non lus")
        self.f_attach = ft.Checkbox(label="Avec pièces jointes")
        self.result = ft.Text("")
        self.preview = ft.ListView(expand=True, spacing=2)
        self.rows: list[dict] = []
        self.rule_name = ft.TextField(label="Nom de la règle", dense=True, width=240)
        self.rule_action = w.dd("Action de la règle", BULK_ACTIONS, "trash", width=240)
        return ft.Column([
            ft.Row([self.f_sender, self.f_domain], wrap=True),
            ft.Row([self.f_subject, self.f_older, self.f_larger, self.f_kind], wrap=True),
            ft.Row([self.f_news, self.f_unread, self.f_attach,
                    ft.FilledButton(content="Prévisualiser", icon=ft.Icons.SEARCH, on_click=lambda e: self.refresh())],
                   wrap=True),
            self.result,
            self.p.action_bar(lambda: self.rows, self.criteria),
            ft.Row([self.rule_name, self.rule_action,
                    ft.OutlinedButton(content="Enregistrer comme règle", icon=ft.Icons.RULE, on_click=self.save_rule)],
                   wrap=True),
            self.preview,
        ], expand=True, spacing=8)

    def criteria(self) -> Criteria:
        def nums(v):
            try:
                return int(v or 0)
            except ValueError:
                return 0
        split = lambda v: [x.strip().lower() for x in (v or "").split(",") if x.strip()]  # noqa: E731
        return Criteria(senders=split(self.f_sender.value), domains=split(self.f_domain.value),
                        subject_contains=(self.f_subject.value or "").strip(), older_than_days=nums(self.f_older.value),
                        larger_than_kb=nums(self.f_larger.value), newsletters_only=bool(self.f_news.value),
                        unread_only=bool(self.f_unread.value), with_attachments=bool(self.f_attach.value),
                        folder_kinds=[self.f_kind.value] if self.f_kind.value else [])

    def refresh(self) -> None:
        c = self.criteria()
        self.rows = cleanup.select(self.ctx, c)
        self.result.value = (f"{len(self.rows)} message(s), {human_size(sum(r['size'] or 0 for r in self.rows))} — "
                             f"{c.describe()}")
        self.preview.controls = [w.message_line(r) for r in self.rows[:200]]
        try:
            self.control.update()
        except Exception:
            pass

    def save_rule(self, _) -> None:
        c = self.criteria()
        if c.describe() == "tous les messages":
            self.app.snack("Ajoute au moins un critère avant d'enregistrer une règle.")
            return
        cleanup.save_rule(self.ctx, self.rule_name.value or c.describe(), c, self.rule_action.value or "trash")
        self.app.snack("Règle enregistrée (onglet Règles).")


class RulesTab(_Tab):
    def build(self) -> ft.Control:
        self.list = ft.Column(spacing=8)
        return ft.Column([
            ft.Text("Les règles s'appliquent au cache local : lance une analyse avant pour traiter les nouveaux mails "
                    "(le bouton « Exécuter » le fait pour toi).", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([ft.FilledButton(content="Analyser puis exécuter toutes les règles", icon=ft.Icons.PLAY_ARROW,
                                    on_click=lambda e: self.run(None, False)),
                    ft.OutlinedButton(content="Simulation", icon=ft.Icons.VISIBILITY,
                                      on_click=lambda e: self.run(None, True))], wrap=True),
            self.list], expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)

    def refresh(self) -> None:
        rules = cleanup.list_rules(self.ctx)
        self.list.controls = [self._card(r) for r in rules] or [
            w.empty("Aucune règle. Crée-en depuis Recherche, Expéditeurs ou Newsletters.", ft.Icons.RULE)]
        try:
            self.control.update()
        except Exception:
            pass

    def _card(self, r: dict) -> ft.Control:
        target = f" → {r['target']}" if r["target"] else ""
        return ft.Card(content=ft.Container(padding=10, content=ft.Row([
            ft.Switch(value=bool(r["enabled"]), on_change=lambda e, i=r["id"]: self.ctx.db.execute(
                "UPDATE rules SET enabled=? WHERE id=?", (int(e.control.value), i))),
            ft.Column([ft.Text(r["name"], weight=ft.FontWeight.BOLD),
                       ft.Text(f"{ACTIONS.get(r['action'], r['action'])}{target} · {r['criteria_obj'].describe()}",
                               size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                       ft.Text(f"Dernière exécution : {w.fmt_date(r['last_run'], True)}", size=11)],
                      expand=True, spacing=1),
            ft.IconButton(ft.Icons.PLAY_ARROW, tooltip="Exécuter", on_click=lambda e, i=r["id"]: self.run([i], False)),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Supprimer",
                          on_click=lambda e, i=r["id"]: (self.ctx.db.execute("DELETE FROM rules WHERE id=?", (i,)),
                                                         self.refresh())),
        ])))

    def run(self, ids: list[int] | None, dry: bool) -> None:
        from effaceur.core import scanner

        def job(progress, cancel):
            if not dry:
                scanner.scan_all(self.ctx, progress, cancel)
            return cleanup.run_rules(self.ctx, dry_run=dry, rule_ids=ids)

        def done(out):
            lines = [f"{name} : {res.affected} message(s)" + (f" — {'; '.join(res.errors)}" if res.errors else "")
                     for name, res in out]
            self.app.info("Simulation des règles" if dry else "Règles exécutées", "\n".join(lines) or "Aucune règle active.")
        self.app.run_task("Règles", job, done)


class FoldersTab(_Tab):
    def build(self) -> ft.Control:
        self.list = ft.ListView(expand=True, spacing=2)
        return ft.Column([ft.Text("Taille des dossiers (d'après la dernière analyse).", size=12,
                                  color=ft.Colors.ON_SURFACE_VARIANT), self.list], expand=True)

    def refresh(self) -> None:
        rows = cleanup.folder_stats(self.ctx)
        total = max((r["s"] for r in rows), default=1) or 1
        self.list.controls = [ft.Container(padding=6, content=ft.Column([
            ft.Row([ft.Text(f"{r['account']} / {r['display']}", expand=True, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"{r['n']} · {human_size(r['s'])}", weight=ft.FontWeight.BOLD)]),
            ft.ProgressBar(value=r["s"] / total)], spacing=2)) for r in rows] or [w.empty("Lance une analyse.")]
        try:
            self.control.update()
        except Exception:
            pass
