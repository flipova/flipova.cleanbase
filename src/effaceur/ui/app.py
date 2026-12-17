"""Application Flet : verrouillage, navigation adaptative, exécution des tâches de fond."""
from __future__ import annotations

import os
import threading
import time
import traceback
from typing import Any, Callable

import flet as ft

from effaceur import APP_NAME, __version__
from effaceur.core.context import AppContext
from effaceur.core.vault import VaultError


WIDE = 840  # au-delà : rail latéral ; en dessous : barre du bas (téléphone)


class EffaceurApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.ctx = AppContext()
        self.busy = False
        self.cancel_event: threading.Event | None = None
        self.views: list = []
        self.index = 0
        self._wide: bool | None = None
        # services natifs (enregistrés automatiquement auprès de la page)
        self.file_picker = ft.FilePicker()
        self.launcher = ft.UrlLauncher()
        self.clipboard = ft.Clipboard()
        # bandeau de progression partagé
        self.progress_text = ft.Text("", size=12, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.progress_bar = ft.ProgressBar(value=None)
        self.progress_box = ft.Container(
            visible=False, padding=ft.Padding.symmetric(horizontal=12, vertical=6),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            content=ft.Column([ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2), self.progress_text,
                                       ft.TextButton(content="Annuler", on_click=self._cancel)]),
                               self.progress_bar], spacing=4))
        self.body = ft.Container(expand=True, padding=ft.Padding.only(left=16, right=16, top=8, bottom=8))

    # --- démarrage ------------------------------------------------------
    def start(self) -> None:
        p = self.page
        p.title = APP_NAME
        p.theme = ft.Theme(color_scheme_seed=ft.Colors.TEAL)
        p.dark_theme = ft.Theme(color_scheme_seed=ft.Colors.TEAL)
        p.theme_mode = ft.ThemeMode.SYSTEM
        p.padding = 0
        p.on_resize = self._on_resize
        self.show_lock()

    @property
    def mobile(self) -> bool:
        return self.page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)

    def show_lock(self) -> None:
        creating = not self.ctx.vault.exists()
        pw = ft.TextField(label="Mot de passe maître", password=True, can_reveal_password=True, autofocus=True,
                          width=340, on_submit=lambda e: go(e))
        pw2 = ft.TextField(label="Confirmer le mot de passe", password=True, can_reveal_password=True, width=340,
                           visible=creating, on_submit=lambda e: go(e))
        err = ft.Text("", color=ft.Colors.ERROR)

        def go(_):
            err.value = ""
            try:
                if creating:
                    if pw.value != pw2.value:
                        err.value = "Les deux mots de passe ne correspondent pas."
                        self.page.update()
                        return
                    self.ctx.vault.create(pw.value or "")
                elif not self.ctx.vault.unlock(pw.value or ""):
                    err.value = "Mot de passe incorrect."
                    self.page.update()
                    return
            except VaultError as ex:
                err.value = str(ex)
                self.page.update()
                return
            self.show_shell()

        intro = ("Choisis un mot de passe maître. Il chiffre les mots de passe de tes boîtes mail sur cet appareil. "
                 "Il n'est stocké nulle part : s'il est perdu, il faudra ressaisir les comptes."
                 if creating else "Déverrouille ton coffre pour accéder à tes comptes.")
        self.page.controls.clear()
        self.page.add(ft.SafeArea(expand=True, content=ft.Container(
            expand=True, alignment=ft.Alignment.CENTER, padding=20,
            content=ft.Column([
                ft.Icon(ft.Icons.SHIELD_OUTLINED, size=64, color=ft.Colors.TEAL),
                ft.Text(APP_NAME, size=30, weight=ft.FontWeight.BOLD),
                ft.Text("Efface ton empreinte numérique et fais le ménage dans tes mails.",
                        text_align=ft.TextAlign.CENTER),
                ft.Container(ft.Text(intro, size=13, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER),
                             width=380),
                pw, pw2, err,
                ft.FilledButton(content="Créer le coffre" if creating else "Déverrouiller",
                                icon=ft.Icons.LOCK_OPEN, on_click=go, width=340),
                ft.Text(f"v{__version__} · données stockées uniquement sur cet appareil", size=11,
                        color=ft.Colors.OUTLINE),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12, tight=True,
                scroll=ft.ScrollMode.AUTO),
        )))
        self.page.update()

    # --- coquille principale -------------------------------------------------
    def show_shell(self) -> None:
        from .views.accounts import AccountsView
        from .views.cleanup_view import CleanupView
        from .views.dashboard import DashboardView
        from .views.gdpr_view import GdprView
        from .views.settings import SettingsView

        self.views = [DashboardView(self), AccountsView(self), CleanupView(self), GdprView(self), SettingsView(self)]
        self._wide = None
        self._layout()
        self.navigate(0)

    NAV = [
        (ft.Icons.SPACE_DASHBOARD_OUTLINED, ft.Icons.SPACE_DASHBOARD, "Accueil"),
        (ft.Icons.ALTERNATE_EMAIL, ft.Icons.ALTERNATE_EMAIL, "Boîtes"),
        (ft.Icons.CLEANING_SERVICES_OUTLINED, ft.Icons.CLEANING_SERVICES, "Ménage"),
        (ft.Icons.GAVEL_OUTLINED, ft.Icons.GAVEL, "Courtiers"),
        (ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS, "Réglages"),
    ]

    def _layout(self) -> None:
        wide = (self.page.width or 1000) >= WIDE
        if wide == self._wide:
            return
        self._wide = wide
        p = self.page
        p.controls.clear()
        main = ft.Column([self.progress_box, self.body], expand=True, spacing=0)
        if wide:
            p.navigation_bar = None
            self.rail = ft.NavigationRail(
                selected_index=self.index, label_type=ft.NavigationRailLabelType.ALL, min_width=88,
                leading=ft.Container(ft.Icon(ft.Icons.SHIELD, color=ft.Colors.TEAL, size=32),
                                     padding=ft.Padding.only(top=12, bottom=8)),
                destinations=[ft.NavigationRailDestination(icon=i, selected_icon=s, label=l) for i, s, l in self.NAV],
                on_change=lambda e: self.navigate(e.control.selected_index))
            p.add(ft.SafeArea(expand=True, content=ft.Row([self.rail, ft.VerticalDivider(width=1), main],
                                                          expand=True, spacing=0)))
        else:
            self.rail = None
            p.navigation_bar = ft.NavigationBar(
                selected_index=self.index,
                destinations=[ft.NavigationBarDestination(icon=i, selected_icon=s, label=l) for i, s, l in self.NAV],
                on_change=lambda e: self.navigate(e.control.selected_index))
            p.add(ft.SafeArea(expand=True, content=main))
        p.update()

    def _on_resize(self, e) -> None:
        if self.views:
            self._layout()

    def navigate(self, index: int) -> None:
        self.index = index
        if self.rail:
            self.rail.selected_index = index
        if self.page.navigation_bar:
            self.page.navigation_bar.selected_index = index
        view = self.views[index]
        self.body.content = view.control
        try:
            view.refresh()
        except Exception as ex:
            self.snack(f"Erreur d'affichage : {ex}", error=True)
            traceback.print_exc()
        self.page.update()

    def refresh_current(self) -> None:
        if self.views:
            try:
                self.views[self.index].refresh()
            except Exception:
                traceback.print_exc()

    # --- utilitaires UI -----------------------------------------------------
    def snack(self, text: str, error: bool = False) -> None:
        self.page.show_dialog(ft.SnackBar(
            content=ft.Text(text, color=ft.Colors.ON_ERROR_CONTAINER if error else None),
            bgcolor=ft.Colors.ERROR_CONTAINER if error else None, duration=ft.Duration(seconds=5 if error else 3),
            show_close_icon=True))

    def confirm(self, title: str, text: str, on_yes: Callable[[], Any], yes: str = "Confirmer",
                danger: bool = False, extra: ft.Control | None = None) -> None:
        def close(_):
            self.page.pop_dialog()

        def ok(_):
            self.page.pop_dialog()
            on_yes()

        content: list[ft.Control] = [ft.Text(text)]
        if extra:
            content.append(extra)
        self.page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text(title), content=ft.Column(content, tight=True, width=460),
            actions=[ft.TextButton(content="Annuler", on_click=close),
                     ft.FilledButton(content=yes, on_click=ok,
                                     style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR) if danger else None)]))

    def info(self, title: str, content: ft.Control | str, actions: list[ft.Control] | None = None) -> None:
        body = ft.Text(content, selectable=True) if isinstance(content, str) else content
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(title), scrollable=True, content=ft.Container(body, width=560),
            actions=(actions or []) + [ft.TextButton(content="Fermer", on_click=lambda e: self.page.pop_dialog())]))

    def open_url(self, url: str) -> None:
        async def _go():
            await self.launcher.launch_url(url)
        self.page.run_task(_go)

    def copy(self, text: str, note: str = "Copié dans le presse-papiers") -> None:
        async def _go():
            await self.clipboard.set(text)
            self.snack(note)
        self.page.run_task(_go)

    def save_file(self, path: str, suggested: str | None = None) -> None:
        """Propose d'enregistrer un export où l'utilisateur le souhaite (indispensable sur Android)."""
        with open(path, "rb") as fh:
            data = fh.read()

        async def _go():
            try:
                dest = await self.file_picker.save_file(dialog_title="Enregistrer l'export",
                                                        file_name=suggested or os.path.basename(path), src_bytes=data)
            except Exception as ex:
                self.snack(f"Enregistrement impossible : {ex}", error=True)
                return
            if dest:
                if not self.mobile and (not os.path.exists(dest) or os.path.getsize(dest) == 0):
                    with open(dest, "wb") as fh:
                        fh.write(data)
                self.snack(f"Enregistré : {dest}")
        self.page.run_task(_go)

    # --- tâches de fond --------------------------------------------------------
    def run_task(self, label: str, fn: Callable[[Callable[[str, float], None], threading.Event], Any],
                 on_done: Callable[[Any], None] | None = None) -> None:
        if self.busy:
            self.snack("Une tâche est déjà en cours, patiente ou annule-la.")
            return
        self.busy = True
        self.cancel_event = threading.Event()
        self.progress_text.value = label
        self.progress_bar.value = None
        self.progress_box.visible = True
        self.page.update()
        last = [0.0]

        def progress(msg: str, frac: float) -> None:
            now = time.time()
            if now - last[0] < 0.2 and frac < 1:
                return
            last[0] = now
            self.progress_text.value = msg
            self.progress_bar.value = max(0.0, min(1.0, frac)) if frac else None
            try:
                self.progress_box.update()
            except Exception:
                pass

        def worker():
            result, error = None, None
            try:
                result = fn(progress, self.cancel_event)
            except Exception as ex:  # remonté à l'utilisateur
                error = ex
                traceback.print_exc()
            self.busy = False
            self.progress_box.visible = False
            if error:
                self.snack(f"{label} : {error}", error=True)
            elif on_done:
                try:
                    on_done(result)
                except Exception as ex:
                    self.snack(str(ex), error=True)
            self.refresh_current()
            self.page.update()

        self.page.run_thread(worker)

    def _cancel(self, _) -> None:
        if self.cancel_event:
            self.cancel_event.set()
            self.progress_text.value = "Annulation demandée…"
            self.page.update()

    def lock(self) -> None:
        self.ctx.vault.lock()
        self.views = []
        self.page.navigation_bar = None
        self._wide = None
        self.show_lock()


def main(page: ft.Page) -> None:
    EffaceurApp(page).start()
