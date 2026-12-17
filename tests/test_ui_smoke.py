"""Construit toute l'interface Flet sans écran (connexion factice) pour détecter les erreurs d'API.

Parcourt l'écran de verrouillage, chaque vue, chaque onglet, et quelques dialogues,
sur une base contenant de vraies données issues du serveur IMAP de test.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import flet as ft
import msgpack
import pytest
from flet.controls.base_control import BaseControl
from flet.messaging.protocol import configure_encode_object_for_msgpack
from flet.messaging.connection import Connection
from flet.messaging.session import Session
from flet.pubsub.pubsub_hub import PubSubHub


class DummyConnection(Connection):
    def __init__(self, loop):
        super().__init__()
        self.loop = loop
        self.executor = ThreadPoolExecutor(4)
        self.pubsubhub = PubSubHub(loop=loop, executor=self.executor)
        self.sent = 0

    def send_message(self, message):
        # même encodage que le vrai serveur : détecte les valeurs non sérialisables
        msgpack.packb([message.action, message.body], default=configure_encode_object_for_msgpack(BaseControl))
        self.sent += 1

    def dispose(self):
        pass


def _make_page():
    loop = asyncio.new_event_loop()
    conn = DummyConnection(loop)
    session = Session(conn)
    page = session.page
    page.width, page.height = 1200, 800
    # comme lors de l'enregistrement du client : montage initial de la page
    msgpack.packb(session.get_page_patch(), default=configure_encode_object_for_msgpack(BaseControl))
    return loop, session, page


def _walk(control, seen=None):
    """Parcourt l'arbre de contrôles (pour forcer la sérialisation de tout)."""
    seen = seen if seen is not None else set()
    if control is None or id(control) in seen:
        return
    seen.add(id(control))
    for attr in ("content", "controls", "tabs", "destinations", "actions", "leading", "trailing", "title", "subtitle"):
        v = getattr(control, attr, None)
        if isinstance(v, list):
            for c in v:
                _walk(c, seen)
        elif isinstance(v, ft.BaseControl):
            _walk(v, seen)


def _serialize(page):
    """Calcule et encode le patch de la page, comme lors d'un vrai affichage."""
    page.update()


@pytest.fixture()
def populated_ctx(ctx, imap_server, smtp_server):
    from effaceur.core import gdpr, scanner
    from test_integration import _account, _append, _msg

    aid = _account(ctx, imap_server, smtp_server)
    for i in range(3):
        _append(imap_server, "INBOX", _msg("Boutique <news@boutique.fr>", f"Promo {i}",
                                           unsub="<https://boutique.fr/u>", one_click=True))
    _append(imap_server, "INBOX", _msg("Netflix <info@netflix.com>", "Bienvenue"))
    scanner.scan_account(ctx, aid)
    gdpr.save_profile(ctx, {"full_name": "Test", "email": "demouser@example.com"})
    gdpr.create_request(ctx, "broker", "sirdata", aid)
    gdpr.create_request(ctx, "broker", "kaspr", aid)
    return ctx


def test_ui_builds_everywhere(populated_ctx, monkeypatch):
    from effaceur.ui import app as app_mod

    loop, session, page = _make_page()
    asyncio.set_event_loop(loop)
    monkeypatch.setattr(app_mod, "AppContext", lambda: populated_ctx)

    async def scenario():
        a = app_mod.EffaceurApp(page)
        a.start()  # coffre déjà créé -> écran de déverrouillage
        _serialize(page)
        a.show_shell()
        _serialize(page)
        for i in range(len(a.views)):
            a.navigate(i)
            _serialize(page)
        # sous-onglets
        cv = a.views[2]
        for i, tab in enumerate(cv.subtabs):
            cv.current = i
            tab.refresh()
            _serialize(page)
        gv = a.views[3]
        for i, tab in enumerate(gv.subtabs):
            gv.current = i
            tab.refresh()
            _serialize(page)
        # sélection + dialogue de confirmation
        cv.senders_tab.list.selected = {"news@boutique.fr"}
        cv.act(cv.senders_tab.rows(), "trash", rule_criteria=cv.senders_tab.criteria())
        a.page.pop_dialog()
        # dialogue d'ajout de compte
        a.views[1].edit(None)
        _serialize(page)
        a.page.pop_dialog()
        a.views[1].edit(populated_ctx.db.accounts()[0])
        _serialize(page)
        a.page.pop_dialog()
        # suivi : voir le texte d'une demande
        tr = gv.tracking_tab
        tr.filter.value = "all"
        tr.refresh()
        req = populated_ctx.db.query("SELECT * FROM requests LIMIT 1")[0]
        tr.view_text(req)
        _serialize(page)
        a.page.pop_dialog()
        tr.complaint(dict(req, sent_at=1.0, resend_count=0))
        a.page.pop_dialog()
        # tâche de fond réelle (analyse IMAP) via page.run_thread
        a.navigate(0)
        a.views[0].scan_all(None)
        for _ in range(200):
            if not a.busy:
                break
            await asyncio.sleep(0.05)
        assert not a.busy
        assert not a.progress_box.visible
        # coche/décoche via les gestionnaires d'événements
        a.navigate(2)
        sl = cv.senders_tab.list
        sl._toggle_all(type("E", (), {"control": type("C", (), {"value": True})()})())
        assert len(sl.selected) == len(sl.rows) > 0
        # passage en mode téléphone
        page.width = 400
        a._on_resize(None)
        _serialize(page)
        assert page.navigation_bar is not None
        a.lock()
        _serialize(page)

    loop.run_until_complete(scenario())
    loop.close()
