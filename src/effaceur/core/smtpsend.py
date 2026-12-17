"""Envoi d'emails (demandes RGPD, désabonnements par mail) via SMTP."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid


class SmtpError(Exception):
    pass


def build_message(sender: str, to: str, subject: str, body: str, sender_name: str = "",
                  reply_to: str | None = None, extra_headers: dict | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = f"{sender_name} <{sender}>" if sender_name else sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    domain = sender.rsplit("@", 1)[-1] if "@" in sender else None
    msg["Message-ID"] = make_msgid(domain=domain)
    if reply_to:
        msg["Reply-To"] = reply_to
    for k, v in (extra_headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    return msg


def send(host: str, port: int, security: str, username: str, msg: EmailMessage,
         password: str | None = None, oauth_token: str | None = None, timeout: int = 60) -> str:
    """Envoie et retourne le Message-ID."""
    if not host:
        raise SmtpError("Aucun serveur SMTP configuré pour ce compte.")
    ctx = ssl.create_default_context()
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, int(port), context=ctx, timeout=timeout)
        else:
            server = smtplib.SMTP(host, int(port), timeout=timeout)
            server.ehlo()
            if security == "starttls":
                server.starttls(context=ctx)
                server.ehlo()
        with server:
            if oauth_token:
                auth = f"user={username}\x01auth=Bearer {oauth_token}\x01\x01"
                server.auth("XOAUTH2", lambda challenge=None: auth if challenge is None else "",
                            initial_response_ok=True)
            elif password and server.has_extn("auth"):
                server.login(username, password)
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise SmtpError(f"Authentification SMTP refusée : {e.smtp_error!r}") from e
    except (smtplib.SMTPException, OSError) as e:
        raise SmtpError(f"Envoi impossible : {e}") from e
    return str(msg["Message-ID"])

