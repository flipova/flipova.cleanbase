from __future__ import annotations

import flet as ft

from effaceur.core import cleanup, oauth, providers, scanner

from .. import widgets as w
from . import View

AUTH_LABELS = {"password": "Mot de passe / mot de passe d'application", "oauth_google": "OAuth Google",
               "oauth_microsoft": "OAuth Microsoft"}
SECURITY = [("ssl", "SSL/TLS"), ("starttls", "STARTTLS"), ("none", "Aucune (local)")]


class AccountsView(View):
    def build(self) -> ft.Control:
        self.list = ft.Column(spacing=10)
        return ft.Column([
            ft.Row([w.title("Boîtes mail", "Ajoute autant de comptes que tu veux : Gmail, Outlook, Orange, Free…"),
                    ft.FilledButton(content="Ajouter", icon=ft.Icons.ADD, on_click=lambda e: self.edit(None))],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
            self.list,
        ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=14)

    def refresh(self) -> None:
        accts = self.ctx.db.accounts()
        counts = {r["account_id"]: r for r in self.ctx.db.query(
            "SELECT account_id, COUNT(*) n, COALESCE(SUM(size),0) s FROM messages GROUP BY account_id")}
        if not accts:
            self.list.controls = [w.empty("Aucune boîte mail. Clique sur « Ajouter » pour commencer.",
                                          ft.Icons.ALTERNATE_EMAIL)]
        else:
            self.list.controls = [self._card(a, counts.get(a["id"])) for a in accts]
        self.update()

    def _card(self, a: dict, c: dict | None) -> ft.Control:
        info = f"{c['n']} messages · {cleanup.human_size(c['s'])}" if c else "Pas encore analysé"
        return ft.Card(content=ft.Container(padding=14, content=ft.Column([
            ft.Row([ft.Icon(ft.Icons.MAIL, color=ft.Colors.TEAL),
                    ft.Column([ft.Text(a["label"], weight=ft.FontWeight.BOLD),
                               ft.Text(f"{a['email']} · {a['imap_host']} · {AUTH_LABELS.get(a['auth'], a['auth'])}",
                                       size=12, color=ft.Colors.ON_SURFACE_VARIANT)], spacing=1, expand=True),
                    ft.Switch(value=bool(a["enabled"]), tooltip="Inclure dans les analyses",
                              on_change=lambda e, i=a["id"]: self._toggle(i, e.control.value))]),
            ft.Text(f"{info} · dernière analyse : {w.fmt_date(a['last_scan'], True)}", size=12),
            ft.Row(wrap=True, spacing=6, run_spacing=6, controls=[
                ft.OutlinedButton(content="Tester", icon=ft.Icons.WIFI_TETHERING, on_click=lambda e: self.test(a)),
                ft.OutlinedButton(content="Analyser", icon=ft.Icons.SYNC, on_click=lambda e: self.scan(a)),
                ft.OutlinedButton(content="Vider la corbeille", icon=ft.Icons.DELETE_FOREVER,
                                  on_click=lambda e: self.empty(a, "trash")),
                ft.OutlinedButton(content="Vider les indésirables", icon=ft.Icons.REPORT_OFF,
                                  on_click=lambda e: self.empty(a, "junk")),
                ft.IconButton(ft.Icons.EDIT, tooltip="Modifier", on_click=lambda e: self.edit(a)),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Retirer de l'appli", on_click=lambda e: self.remove(a)),
            ]),
        ], spacing=8)))

    # --- actions ---------------------------------------------------------
    def _toggle(self, account_id: int, value: bool) -> None:
        self.ctx.db.execute("UPDATE accounts SET enabled=? WHERE id=?", (int(value), account_id))

    def test(self, a: dict) -> None:
        self.app.run_task(f"Test de {a['label']}", lambda p, c: self.ctx.test_account(a),
                          lambda r: self.app.snack(r[1], error=not r[0]))

    def scan(self, a: dict) -> None:
        def done(rep):
            msg = f"{a['label']} : {rep.new_messages} nouveaux messages, {rep.total} au total"
            if rep.errors:
                msg += f" ({len(rep.errors)} dossier(s) en erreur)"
            self.app.snack(msg, error=bool(rep.errors))
        self.app.run_task(f"Analyse de {a['label']}", lambda p, c: scanner.scan_account(self.ctx, a["id"], progress=p,
                                                                                       cancel=c), done)

    def empty(self, a: dict, kind: str) -> None:
        name = "la corbeille" if kind == "trash" else "les indésirables"

        def go():
            self.app.run_task(f"Vidage de {name}", lambda p, c: cleanup.empty_folder(self.ctx, a["id"], kind),
                              lambda r: self.app.snack("; ".join(r.errors) if r.errors else
                                                       f"{r.affected} message(s) supprimé(s) définitivement",
                                                       error=bool(r.errors)))
        self.app.confirm(f"Vider {name} ?", f"Tous les messages de {name} de {a['label']} seront supprimés "
                                           "définitivement. Cette action est irréversible.", go, "Vider", danger=True)

    def remove(self, a: dict) -> None:
        self.app.confirm("Retirer ce compte ?", f"{a['label']} sera retiré de l'appli (cache et mot de passe "
                                               "effacés). Aucun mail n'est supprimé sur le serveur.",
                         lambda: (self.ctx.forget_account(a["id"]), self.refresh()), "Retirer", danger=True)

    # --- formulaire ------------------------------------------------------------
    def edit(self, a: dict | None) -> None:
        data = dict(a) if a else providers.account_defaults("")
        manual = {"hosts": bool(a)}
        email = ft.TextField(label="Adresse email", value=data.get("email", ""), keyboard_type=ft.KeyboardType.EMAIL,
                             autofocus=not a)
        label = ft.TextField(label="Nom affiché", value=data.get("label", ""))
        prov = w.dd("Fournisseur", [(k, p["label"]) for k, p in providers.PROVIDERS.items()], data.get("provider"))
        auth = w.dd("Connexion", [(k, AUTH_LABELS[k]) for k in AUTH_LABELS], data.get("auth"))
        user = ft.TextField(label="Identifiant", value=data.get("username", ""))
        pw = ft.TextField(label="Mot de passe" + (" (laisser vide pour ne pas changer)" if a else ""),
                          password=True, can_reveal_password=True)
        help_txt = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        ih = ft.TextField(label="Serveur IMAP", value=data.get("imap_host", ""), expand=2)
        ip = ft.TextField(label="Port", value=str(data.get("imap_port", 993)), width=90,
                          keyboard_type=ft.KeyboardType.NUMBER)
        isec = w.dd("Sécurité", SECURITY, data.get("imap_security", "ssl"), width=150)
        sh = ft.TextField(label="Serveur SMTP", value=data.get("smtp_host", ""), expand=2)
        sp = ft.TextField(label="Port", value=str(data.get("smtp_port", 465)), width=90,
                          keyboard_type=ft.KeyboardType.NUMBER)
        ssec = w.dd("Sécurité", SECURITY, data.get("smtp_security", "ssl"), width=150)
        status = ft.Text("")

        def apply_provider(key: str, from_email: bool = False):
            d = providers.account_defaults(email.value or "", key)
            if not manual["hosts"] or not from_email:
                ih.value, ip.value, isec.value = d["imap_host"], str(d["imap_port"]), d["imap_security"]
                sh.value, sp.value, ssec.value = d["smtp_host"], str(d["smtp_port"]), d["smtp_security"]
                auth.value = d["auth"]
            if not user.value or from_email:
                user.value = d["username"]
            help_txt.value = providers.PROVIDERS[key]["help"]
            pw.visible = auth.value == "password"

        def on_email(_):
            if not a:
                prov.value = providers.guess_provider(email.value or "")
                apply_provider(prov.value, from_email=True)
                label.value = email.value
            self.app.page.update()

        def on_prov(_):
            apply_provider(prov.value)
            self.app.page.update()

        def on_auth(_):
            pw.visible = auth.value == "password"
            self.app.page.update()

        email.on_blur = on_email
        email.on_submit = on_email
        prov.on_select = on_prov
        auth.on_select = on_auth
        help_txt.value = providers.PROVIDERS.get(data.get("provider") or "custom", {}).get("help", "")
        pw.visible = (data.get("auth") or "password") == "password"

        def collect() -> dict:
            return {"id": a["id"] if a else None, "label": label.value or email.value, "email": (email.value or "").strip(),
                    "provider": prov.value, "imap_host": (ih.value or "").strip(), "imap_port": int(ip.value or 993),
                    "imap_security": isec.value, "smtp_host": (sh.value or "").strip(),
                    "smtp_port": int(sp.value or 465), "smtp_security": ssec.value,
                    "username": (user.value or "").strip(), "auth": auth.value, "enabled": 1}

        def save(_):
            try:
                d = collect()
            except ValueError:
                status.value = "Port invalide."
                self.app.page.update()
                return
            if not d["email"] or not d["imap_host"]:
                status.value = "Email et serveur IMAP obligatoires."
                self.app.page.update()
                return
            aid = self.ctx.db.save_account(d)
            if d["auth"] == "password" and pw.value:
                self.ctx.set_password(aid, pw.value)
            self.app.page.pop_dialog()
            self.refresh()
            acct = self.ctx.db.account(aid)
            if d["auth"].startswith("oauth") and not self.ctx.vault.get(f"acct:{aid}:oauth"):
                self.authorize(acct)
            else:
                self.test(acct)

        advanced = ft.ExpansionTile(title=ft.Text("Serveurs (avancé)"), controls=[
            ft.Row([ih, ip]), isec, ft.Row([sh, sp]), ssec], maintain_state=True)
        actions = [ft.TextButton(content="Annuler", on_click=lambda e: self.app.page.pop_dialog()),
                   ft.FilledButton(content="Enregistrer et tester", on_click=save)]
        if a and a["auth"].startswith("oauth"):
            actions.insert(1, ft.OutlinedButton(content="Ré-autoriser",
                                                on_click=lambda e: (self.app.page.pop_dialog(), self.authorize(a))))
        self.app.page.show_dialog(ft.AlertDialog(
            modal=True, scrollable=True, title=ft.Text("Modifier la boîte" if a else "Ajouter une boîte mail"),
            content=ft.Container(width=520, content=ft.Column(
                [email, label, prov, auth, user, pw, help_txt, advanced, status], tight=True, spacing=10)),
            actions=actions))

    def authorize(self, acct: dict) -> None:
        cfg_key = "oauth:google" if acct["auth"] == "oauth_google" else "oauth:microsoft"
        cfg = self.ctx.vault.get(cfg_key) or {}
        if not cfg.get("client_id"):
            self.app.info("Identifiant OAuth manquant",
                          "Pour utiliser OAuth, renseigne l'identifiant d'application dans Réglages > OAuth "
                          "(procédure détaillée dans docs/OAUTH.md). Sinon, utilise un mot de passe d'application.")
            return
        if acct["auth"] == "oauth_google":
            def job(progress, cancel):
                progress("Autorise l'accès dans le navigateur qui vient de s'ouvrir…", 0)
                return oauth.google_authorize(cfg["client_id"], cfg.get("client_secret", ""), acct["email"],
                                              self.app.open_url)
        else:
            def job(progress, cancel):
                flow = oauth.microsoft_device_start(cfg["client_id"])
                self.app.info("Connexion Microsoft", ft.Column([
                    ft.Text("1. Ouvre la page de connexion Microsoft :"),
                    ft.TextButton(content=flow["verification_uri"],
                                  on_click=lambda e: self.app.open_url(flow["verification_uri"])),
                    ft.Text("2. Saisis ce code :"),
                    ft.Row([ft.Text(flow["user_code"], size=26, weight=ft.FontWeight.BOLD, selectable=True),
                            ft.IconButton(ft.Icons.CONTENT_COPY, on_click=lambda e: self.app.copy(flow["user_code"]))]),
                    ft.Text("Cette fenêtre peut être fermée ; l'appli attend la validation.", size=12),
                ], tight=True))
                progress(f"Code Microsoft : {flow['user_code']} — en attente de validation…", 0)
                return oauth.microsoft_device_poll(cfg["client_id"], flow, cancelled=cancel.is_set)

        def done(tok):
            self.ctx.set_oauth(acct["id"], tok)
            self.app.snack("Autorisation enregistrée.")
            self.test(acct)
        self.app.run_task("Autorisation OAuth", job, done)
