from __future__ import annotations

import flet as ft

from effaceur import __version__
from effaceur.core import catalog, gdpr, paths, templates
from effaceur.core.vault import VaultError

from .. import widgets as w
from . import View


class SettingsView(View):
    def build(self) -> ft.Control:
        self.fields = {k: ft.TextField(label=label, dense=True, multiline=k == "previous_addresses")
                       for k, label in templates.PROFILE_FIELDS.items()}
        self.sender = ft.Dropdown(label="Boîte d'envoi des demandes RGPD", dense=True, options=[], width=360)
        self.country = ft.TextField(label="Code pays (ISO, ex. FR, BE, CH)", dense=True, width=220, max_length=2)
        self.delay = ft.TextField(label="Délai entre deux envois (s)", dense=True, width=220,
                                  keyboard_type=ft.KeyboardType.NUMBER)
        self.limit = ft.TextField(label="Envois max. par lot", dense=True, width=220, keyboard_type=ft.KeyboardType.NUMBER)
        self.g_id = ft.TextField(label="Google client_id", dense=True)
        self.g_secret = ft.TextField(label="Google client_secret", dense=True, password=True, can_reveal_password=True)
        self.m_id = ft.TextField(label="Microsoft client_id (application publique)", dense=True)
        self.new_pw = ft.TextField(label="Nouveau mot de passe maître", password=True, can_reveal_password=True,
                                   dense=True, width=300)
        f = self.fields
        return ft.Column([
            w.title("Réglages"),
            self._section("Profil RGPD", "Ces informations servent uniquement à retrouver ton dossier chez les "
                          "organismes. N'indique que ce que tu veux bien leur confirmer.", [
                ft.ResponsiveRow([ft.Container(f[k], col={"xs": 12, "md": 6}) for k in f]),
                ft.Row([self.sender, self.country], wrap=True),
                ft.Row([self.delay, self.limit], wrap=True),
                ft.FilledButton(content="Enregistrer", icon=ft.Icons.SAVE, on_click=self.save_profile)]),
            self._section("OAuth (facultatif)", "Nécessaire pour les comptes Outlook/Hotmail personnels, optionnel "
                          "pour Gmail (un mot de passe d'application suffit). Procédure : docs/OAUTH.md.", [
                self.g_id, self.g_secret, self.m_id,
                ft.FilledButton(content="Enregistrer", icon=ft.Icons.SAVE, on_click=self.save_oauth)]),
            self._section("Sécurité", "Le coffre chiffre (scrypt + AES) les mots de passe et jetons des boîtes mail.", [
                ft.Row([self.new_pw, ft.OutlinedButton(content="Changer", on_click=self.change_pw)], wrap=True),
                ft.Row([ft.OutlinedButton(content="Verrouiller maintenant", icon=ft.Icons.LOCK, on_click=lambda e: self.app.lock()),
                        ft.OutlinedButton(content="Vider le cache des en-têtes", icon=ft.Icons.CLEANING_SERVICES,
                                          on_click=self.clear_cache)], wrap=True)]),
            self._section("À propos", "", [
                ft.Text(f"Effaceur {__version__} — logiciel libre (MIT). Données : {paths.data_dir()}", size=12,
                        selectable=True),
                ft.Text(f"Catalogues : {len(catalog.brokers())} courtiers (delistd, MIT + ajouts FR) · "
                        f"{len(catalog.companies())} organismes (datarequests.org, CC0).", size=12),
                ft.Text("Aucune donnée ne quitte l'appareil, sauf les connexions directes à tes serveurs mail et les "
                        "désabonnements que tu déclenches.", size=12)]),
        ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=14)

    @staticmethod
    def _section(title: str, help_text: str, controls: list[ft.Control]) -> ft.Control:
        head: list[ft.Control] = [ft.Text(title, size=16, weight=ft.FontWeight.BOLD)]
        if help_text:
            head.append(ft.Text(help_text, size=12, color=ft.Colors.ON_SURFACE_VARIANT))
        return ft.Card(content=ft.Container(padding=14, content=ft.Column(head + controls, spacing=10)))

    def refresh(self) -> None:
        prof = gdpr.get_profile(self.ctx)
        for k, f in self.fields.items():
            f.value = prof.get(k, "")
        accts = self.ctx.db.accounts()
        self.sender.options = [ft.DropdownOption(key=str(a["id"]), text=f"{a['label']} <{a['email']}>") for a in accts]
        cur = self.ctx.db.get_setting("requests_account")
        self.sender.value = str(cur) if cur else (str(accts[0]["id"]) if accts else None)
        self.country.value = self.ctx.db.get_setting("country_code", "FR")
        self.delay.value = str(self.ctx.db.get_setting("send_delay", 3))
        self.limit.value = str(self.ctx.db.get_setting("daily_limit", 150))
        g = self.ctx.vault.get("oauth:google") or {}
        m = self.ctx.vault.get("oauth:microsoft") or {}
        self.g_id.value, self.g_secret.value, self.m_id.value = g.get("client_id", ""), g.get("client_secret", ""), \
            m.get("client_id", "")
        if not prof.get("email") and accts:
            self.fields["email"].value = accts[0]["email"]
        self.update()

    def save_profile(self, _) -> None:
        gdpr.save_profile(self.ctx, {k: f.value or "" for k, f in self.fields.items()})
        if self.sender.value:
            self.ctx.db.set_setting("requests_account", int(self.sender.value))
        self.ctx.db.set_setting("country_code", (self.country.value or "FR").strip().upper()[:2])
        for key, field, default in (("send_delay", self.delay, 3), ("daily_limit", self.limit, 150)):
            try:
                self.ctx.db.set_setting(key, float(field.value) if key == "send_delay" else int(field.value))
            except (TypeError, ValueError):
                self.ctx.db.set_setting(key, default)
        self.app.snack("Profil enregistré.")

    def save_oauth(self, _) -> None:
        self.ctx.vault.set("oauth:google", {"client_id": (self.g_id.value or "").strip(),
                                            "client_secret": (self.g_secret.value or "").strip()})
        self.ctx.vault.set("oauth:microsoft", {"client_id": (self.m_id.value or "").strip()})
        self.app.snack("Identifiants OAuth enregistrés dans le coffre.")

    def change_pw(self, _) -> None:
        try:
            self.ctx.vault.change_password(self.new_pw.value or "")
            self.new_pw.value = ""
            self.app.snack("Mot de passe maître changé.")
            self.update()
        except VaultError as e:
            self.app.snack(str(e), error=True)

    def clear_cache(self, _) -> None:
        def go():
            self.ctx.db.execute("DELETE FROM messages")
            self.ctx.db.execute("UPDATE folders SET uidvalidity=NULL, last_uid=0, total=0")
            self.app.snack("Cache vidé : relance une analyse.")
        self.app.confirm("Vider le cache ?", "Les en-têtes analysés seront oubliés (rien n'est supprimé sur les "
                                             "serveurs). Les demandes RGPD et règles sont conservées.", go, "Vider")
