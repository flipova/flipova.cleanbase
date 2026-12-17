from __future__ import annotations

import flet as ft


class View:
    """Une page de l'application : `control` est affiché, `refresh()` recharge les données."""

    def __init__(self, app):
        self.app = app
        self.ctx = app.ctx
        self.control: ft.Control = self.build()

    def build(self) -> ft.Control:
        raise NotImplementedError

    def refresh(self) -> None:
        pass

    def update(self) -> None:
        try:
            self.control.update()
        except Exception:
            pass
