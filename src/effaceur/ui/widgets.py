"""Briques d'interface réutilisables."""
from __future__ import annotations

import time
from typing import Any, Callable, Iterable

import flet as ft

from effaceur.core.cleanup import human_size

PRIMARY = ft.Colors.TEAL


def fmt_date(ts: float | None, with_time: bool = False) -> str:
    if not ts:
        return "—"
    return time.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y", time.localtime(ts))


def title(text: str, subtitle: str = "") -> ft.Control:
    items: list[ft.Control] = [ft.Text(text, size=22, weight=ft.FontWeight.BOLD)]
    if subtitle:
        items.append(ft.Text(subtitle, size=13, color=ft.Colors.ON_SURFACE_VARIANT))
    return ft.Column(items, spacing=2)


def stat_card(label: str, value: Any, icon, color=PRIMARY, hint: str = "") -> ft.Control:
    return ft.Container(
        col={"xs": 6, "sm": 4, "md": 3},
        padding=14, border_radius=14, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        content=ft.Column([
            ft.Row([ft.Icon(icon, color=color, size=20), ft.Text(label, size=12, color=ft.Colors.ON_SURFACE_VARIANT,
                                                               expand=True, max_lines=2)]),
            ft.Text(str(value), size=24, weight=ft.FontWeight.BOLD),
            *([ft.Text(hint, size=11, color=ft.Colors.ON_SURFACE_VARIANT)] if hint else []),
        ], spacing=4),
    )


def badge(text: str, color=ft.Colors.TEAL_100, text_color=ft.Colors.TEAL_900) -> ft.Control:
    return ft.Container(ft.Text(text, size=11, color=text_color, weight=ft.FontWeight.W_500),
                        bgcolor=color, border_radius=8, padding=ft.Padding.symmetric(horizontal=8, vertical=2))


STATUS_COLORS = {
    "done": (ft.Colors.GREEN_100, ft.Colors.GREEN_900), "no_data": (ft.Colors.GREEN_50, ft.Colors.GREEN_800),
    "sent": (ft.Colors.BLUE_100, ft.Colors.BLUE_900), "followed_up": (ft.Colors.BLUE_50, ft.Colors.BLUE_900),
    "overdue": (ft.Colors.RED_100, ft.Colors.RED_900), "error": (ft.Colors.RED_100, ft.Colors.RED_900),
    "refused": (ft.Colors.RED_50, ft.Colors.RED_900), "complaint": (ft.Colors.PURPLE_100, ft.Colors.PURPLE_900),
    "confirm_needed": (ft.Colors.AMBER_100, ft.Colors.AMBER_900),
    "info_needed": (ft.Colors.AMBER_100, ft.Colors.AMBER_900),
    "form_needed": (ft.Colors.ORANGE_100, ft.Colors.ORANGE_900),
    "manual": (ft.Colors.ORANGE_100, ft.Colors.ORANGE_900),
    "replied": (ft.Colors.CYAN_100, ft.Colors.CYAN_900), "draft": (ft.Colors.GREY_200, ft.Colors.GREY_800),
}


def status_badge(status: str, label: str) -> ft.Control:
    bg, fg = STATUS_COLORS.get(status, (ft.Colors.GREY_200, ft.Colors.GREY_800))
    return badge(label, bg, fg)


def empty(text: str, icon=ft.Icons.INBOX) -> ft.Control:
    return ft.Container(
        padding=30, alignment=ft.Alignment.CENTER,
        content=ft.Column([ft.Icon(icon, size=48, color=ft.Colors.OUTLINE),
                           ft.Text(text, text_align=ft.TextAlign.CENTER, color=ft.Colors.ON_SURFACE_VARIANT)],
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER),
    )


def dd(label: str, options: Iterable[tuple[str, str]], value: str | None = None,
       on_select: Callable | None = None, width: int | None = None, expand: bool | int | None = None) -> ft.Dropdown:
    return ft.Dropdown(label=label, value=value, width=width, expand=expand, dense=True,
                       options=[ft.DropdownOption(key=k, text=t) for k, t in options], on_select=on_select)


class SelectableList(ft.Column):
    """Liste avec cases à cocher, « tout sélectionner » et compteur."""

    def __init__(self, render: Callable[[dict], ft.Control], key: Callable[[dict], Any],
                 on_change: Callable[[], None] | None = None, empty_text: str = "Rien à afficher."):
        super().__init__(expand=True, spacing=4)
        self._render, self._key, self._on_change, self._empty = render, key, on_change, empty_text
        self.rows: list[dict] = []
        self.selected: set = set()
        self.counter = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.all_box = ft.Checkbox(label="Tout", on_change=self._toggle_all)
        self.list = ft.ListView(expand=True, spacing=2)
        self.controls = [ft.Row([self.all_box, self.counter]), self.list]

    def set_rows(self, rows: list[dict]) -> None:
        self.rows = rows
        keys = {self._key(r) for r in rows}
        self.selected &= keys
        self.list.controls = [self._row(r) for r in rows] or [empty(self._empty)]
        self.all_box.value = bool(rows) and len(self.selected) == len(rows)
        self._count()

    def _row(self, r: dict) -> ft.Control:
        k = self._key(r)
        box = ft.Checkbox(value=k in self.selected, data=k, on_change=self._toggle)
        return ft.Container(
            content=ft.Row([box, ft.Container(self._render(r), expand=True)],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=4, vertical=2), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW)

    def _toggle(self, e: ft.ControlEvent) -> None:
        (self.selected.add if e.control.value else self.selected.discard)(e.control.data)
        self._count()
        self.update()

    def _toggle_all(self, e: ft.ControlEvent) -> None:
        self.selected = {self._key(r) for r in self.rows} if e.control.value else set()
        self.list.controls = [self._row(r) for r in self.rows] or [empty(self._empty)]
        self._count()
        self.update()

    def _count(self) -> None:
        self.counter.value = f"{len(self.selected)} sélectionné(s) sur {len(self.rows)}"
        if self._on_change:
            self._on_change()

    def selected_rows(self) -> list[dict]:
        return [r for r in self.rows if self._key(r) in self.selected]


def sender_line(r: dict) -> ft.Control:
    name = r.get("from_name") or r.get("from_addr") or "?"
    tags: list[ft.Control] = []
    if r.get("list_unsub"):
        tags.append(badge("newsletter"))
    if r.get("unread"):
        tags.append(badge(f"{r['unread']} non lus", ft.Colors.BLUE_50, ft.Colors.BLUE_900))
    return ft.Row([
        ft.Column([ft.Text(name, weight=ft.FontWeight.W_600, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                   ft.Text(r.get("from_addr", ""), size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS),
                   ft.Row(tags, spacing=4, wrap=True)], spacing=1, expand=True),
        ft.Column([ft.Text(f"{r.get('n', 0)} mails", weight=ft.FontWeight.BOLD),
                   ft.Text(human_size(r.get("s") or 0), size=12),
                   ft.Text(fmt_date(r.get("last")), size=11, color=ft.Colors.ON_SURFACE_VARIANT)],
                  horizontal_alignment=ft.CrossAxisAlignment.END, spacing=1),
    ])


def message_line(r: dict) -> ft.Control:
    return ft.Row([
        ft.Column([ft.Text(r.get("subject") or "(sans objet)", weight=ft.FontWeight.W_600, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS),
                   ft.Text(f"{r.get('from_addr', '')} · {r.get('folder_display') or r.get('folder', '')}", size=12,
                           color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)],
                  spacing=1, expand=True),
        ft.Column([ft.Text(human_size(r.get("size") or 0), weight=ft.FontWeight.BOLD),
                   ft.Text(fmt_date(r.get("date_ts")), size=11, color=ft.Colors.ON_SURFACE_VARIANT)],
                  horizontal_alignment=ft.CrossAxisAlignment.END, spacing=1),
    ])
