"""OAuth2 pour Gmail (navigateur + boucle locale, PKCE) et Microsoft (code d'appareil).

Les identifiants d'application (client_id / client_secret) sont fournis par l'utilisateur
dans les Réglages (voir docs/OAUTH.md) : aucun secret n'est intégré au logiciel.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPE = "https://mail.google.com/"

MS_TENANT = "common"
MS_DEVICE = f"https://login.microsoftonline.com/{MS_TENANT}/oauth2/v2.0/devicecode"
MS_TOKEN = f"https://login.microsoftonline.com/{MS_TENANT}/oauth2/v2.0/token"
MS_SCOPE = ("offline_access https://outlook.office.com/IMAP.AccessAsUser.All "
            "https://outlook.office.com/SMTP.Send")


class OAuthError(Exception):
    pass


def _post(url: str, data: dict) -> dict:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            raise OAuthError(f"HTTP {e.code} sur {url}") from e
    except urllib.error.URLError as e:
        raise OAuthError(f"Réseau indisponible : {e.reason}") from e


def _with_expiry(tok: dict) -> dict:
    tok = dict(tok)
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    return tok


# --- Google : navigateur + serveur local -----------------------------------
def google_authorize(client_id: str, client_secret: str, login_hint: str,
                     open_url: Callable[[str], None], timeout: int = 300) -> dict:
    verifier = base64.urlsafe_b64encode(os.urandom(40)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(16)
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if qs.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in qs.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Effaceur : autorisation reçue, vous pouvez fermer cet onglet.</h2>".encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    params = {
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": GOOGLE_SCOPE, "access_type": "offline", "prompt": "consent",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
        "login_hint": login_hint,
    }
    thread = threading.Thread(target=server.handle_request, daemon=True)
    server.timeout = timeout
    thread.start()
    open_url(GOOGLE_AUTH + "?" + urllib.parse.urlencode(params))
    thread.join(timeout)
    server.server_close()
    if "code" not in result:
        raise OAuthError(result.get("error", "Autorisation Google non reçue (délai dépassé)."))
    tok = _post(GOOGLE_TOKEN, {
        "client_id": client_id, "client_secret": client_secret, "code": result["code"],
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect,
    })
    if "access_token" not in tok:
        raise OAuthError(tok.get("error_description") or tok.get("error") or "Échange du code refusé")
    tok.update({"provider": "google", "client_id": client_id, "client_secret": client_secret})
    return _with_expiry(tok)


# --- Microsoft : code d'appareil ----------------------------------------------
def microsoft_device_start(client_id: str) -> dict:
    data = _post(MS_DEVICE, {"client_id": client_id, "scope": MS_SCOPE})
    if "device_code" not in data:
        raise OAuthError(data.get("error_description") or "Démarrage OAuth Microsoft refusé")
    return data  # user_code, verification_uri, interval, expires_in, message


def microsoft_device_poll(client_id: str, flow: dict, cancelled: Callable[[], bool] = lambda: False) -> dict:
    interval = int(flow.get("interval", 5))
    deadline = time.time() + int(flow.get("expires_in", 900))
    while time.time() < deadline and not cancelled():
        time.sleep(interval)
        tok = _post(MS_TOKEN, {
            "client_id": client_id, "device_code": flow["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        })
        if "access_token" in tok:
            tok.update({"provider": "microsoft", "client_id": client_id})
            return _with_expiry(tok)
        err = tok.get("error")
        if err == "slow_down":
            interval += 5
        elif err != "authorization_pending":
            raise OAuthError(tok.get("error_description") or err or "Autorisation refusée")
    raise OAuthError("Autorisation Microsoft non terminée à temps.")


# --- rafraîchissement ----------------------------------------------------
def ensure_fresh(tok: dict) -> tuple[dict, bool]:
    """Retourne (jeton valide, a_changé)."""
    if tok.get("expires_at", 0) > time.time():
        return tok, False
    if not tok.get("refresh_token"):
        raise OAuthError("Jeton expiré et sans refresh_token : reconnecte le compte.")
    if tok.get("provider") == "google":
        new = _post(GOOGLE_TOKEN, {
            "client_id": tok["client_id"], "client_secret": tok.get("client_secret", ""),
            "refresh_token": tok["refresh_token"], "grant_type": "refresh_token",
        })
    else:
        new = _post(MS_TOKEN, {
            "client_id": tok["client_id"], "refresh_token": tok["refresh_token"],
            "grant_type": "refresh_token", "scope": MS_SCOPE,
        })
    if "access_token" not in new:
        raise OAuthError(new.get("error_description") or "Rafraîchissement du jeton refusé")
    merged = dict(tok)
    merged.update(new)
    return _with_expiry(merged), True
