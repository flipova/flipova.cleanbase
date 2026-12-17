"""Environnement de test : vrai serveur IMAP (pymap), vrai SMTP (aiosmtpd), serveur HTTP one-click."""
from __future__ import annotations

import http.server
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture()
def imap_server():
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-c", "import sys; from pymap.main import main; sys.exit(main())", "--host", "127.0.0.1", "--port", str(port),
                             "dict"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    import imaplib

    c = imaplib.IMAP4("127.0.0.1", port)
    c.login("demouser", "demopass")
    for folder in ("Sent", "Trash", "Junk"):
        c.create(folder)
    c.append("INBOX", None, None, b"From: Accueil <hello@exemple.net>\r\nSubject: Premier message\r\n\r\nSalut")
    c.logout()
    yield {"host": "127.0.0.1", "port": port, "user": "demouser", "password": "demopass"}
    proc.terminate()
    proc.wait(5)


class _Sink:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):  # noqa: N802
        self.messages.append(envelope)
        return "250 OK"


@pytest.fixture()
def smtp_server():
    from aiosmtpd.controller import Controller

    sink = _Sink()
    port = _free_port()
    ctl = Controller(sink, hostname="127.0.0.1", port=port)
    ctl.start()
    yield {"host": "127.0.0.1", "port": port, "sink": sink}
    ctl.stop()


@pytest.fixture()
def oneclick_server():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            hits.append((self.path, body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield {"url": f"http://127.0.0.1:{srv.server_port}", "hits": hits}
    srv.shutdown()


@pytest.fixture()
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("EFFACEUR_HOME", str(tmp_path))
    from effaceur.core.context import AppContext

    c = AppContext()
    c.vault.create("motdepasse-test")
    yield c
    c.db.close()
