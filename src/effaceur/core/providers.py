"""Réglages IMAP/SMTP des principaux fournisseurs (France + internationaux)."""
from __future__ import annotations

PROVIDERS: dict[str, dict] = {
    "gmail": {
        "label": "Gmail", "domains": ["gmail.com", "googlemail.com"],
        "imap": ("imap.gmail.com", 993, "ssl"), "smtp": ("smtp.gmail.com", 465, "ssl"),
        "auth": ["password", "oauth_google"],
        "help": "Mot de passe d'application : Compte Google > Sécurité > Validation en deux "
                "étapes > Mots de passe des applications. Ou OAuth (voir docs/OAUTH.md).",
    },
    "outlook": {
        "label": "Outlook / Hotmail / Live", "domains": ["outlook.com", "outlook.fr", "hotmail.com",
                                                        "hotmail.fr", "live.com", "live.fr", "msn.com"],
        "imap": ("outlook.office365.com", 993, "ssl"), "smtp": ("smtp-mail.outlook.com", 587, "starttls"),
        "auth": ["oauth_microsoft", "password"],
        "help": "Microsoft exige OAuth pour les comptes personnels : configure un identifiant "
                "d'application (docs/OAUTH.md) puis choisis « OAuth Microsoft ».",
    },
    "yahoo": {
        "label": "Yahoo", "domains": ["yahoo.com", "yahoo.fr", "ymail.com"],
        "imap": ("imap.mail.yahoo.com", 993, "ssl"), "smtp": ("smtp.mail.yahoo.com", 465, "ssl"),
        "auth": ["password"], "help": "Générer un mot de passe d'application dans Sécurité du compte.",
    },
    "icloud": {
        "label": "iCloud", "domains": ["icloud.com", "me.com", "mac.com"],
        "imap": ("imap.mail.me.com", 993, "ssl"), "smtp": ("smtp.mail.me.com", 587, "starttls"),
        "auth": ["password"], "help": "Mot de passe pour app sur appleid.apple.com. Identifiant : "
                                       "la partie avant @ pour l'IMAP.",
    },
    "orange": {
        "label": "Orange / Wanadoo", "domains": ["orange.fr", "wanadoo.fr"],
        "imap": ("imap.orange.fr", 993, "ssl"), "smtp": ("smtp.orange.fr", 465, "ssl"),
        "auth": ["password"], "help": "Activer l'accès « logiciels de messagerie » dans le Mail Orange.",
    },
    "free": {
        "label": "Free", "domains": ["free.fr"],
        "imap": ("imap.free.fr", 993, "ssl"), "smtp": ("smtp.free.fr", 465, "ssl"),
        "auth": ["password"], "help": "Activer IMAP dans les paramètres de Zimbra Free si besoin.",
    },
    "sfr": {
        "label": "SFR / Neuf", "domains": ["sfr.fr", "neuf.fr", "cegetel.net", "club-internet.fr"],
        "imap": ("imap.sfr.fr", 993, "ssl"), "smtp": ("smtp.sfr.fr", 465, "ssl"),
        "auth": ["password"], "help": "",
    },
    "laposte": {
        "label": "La Poste (laposte.net)", "domains": ["laposte.net"],
        "imap": ("imap.laposte.net", 993, "ssl"), "smtp": ("smtp.laposte.net", 465, "ssl"),
        "auth": ["password"], "help": "Autoriser l'accès IMAP dans les préférences laposte.net.",
    },
    "bouygues": {
        "label": "Bouygues (bbox.fr)", "domains": ["bbox.fr"],
        "imap": ("imap4.bbox.fr", 993, "ssl"), "smtp": ("smtp.bbox.fr", 587, "starttls"),
        "auth": ["password"], "help": "",
    },
    "gmx": {
        "label": "GMX", "domains": ["gmx.fr", "gmx.com", "gmx.net", "gmx.de"],
        "imap": ("imap.gmx.com", 993, "ssl"), "smtp": ("mail.gmx.com", 465, "ssl"),
        "auth": ["password"], "help": "Activer POP3/IMAP dans les paramètres GMX.",
    },
    "proton": {
        "label": "Proton Mail (via Bridge)", "domains": ["proton.me", "protonmail.com", "pm.me"],
        "imap": ("127.0.0.1", 1143, "starttls"), "smtp": ("127.0.0.1", 1025, "starttls"),
        "auth": ["password"], "help": "Nécessite Proton Mail Bridge (ordinateur uniquement) : "
                                       "utiliser le mot de passe affiché par Bridge.",
    },
    "mailbox": {
        "label": "mailbox.org", "domains": ["mailbox.org"],
        "imap": ("imap.mailbox.org", 993, "ssl"), "smtp": ("smtp.mailbox.org", 465, "ssl"),
        "auth": ["password"], "help": "",
    },
    "posteo": {
        "label": "Posteo", "domains": ["posteo.de", "posteo.net"],
        "imap": ("posteo.de", 993, "ssl"), "smtp": ("posteo.de", 465, "ssl"),
        "auth": ["password"], "help": "",
    },
    "infomaniak": {
        "label": "Infomaniak", "domains": ["ik.me", "ikmail.com"],
        "imap": ("mail.infomaniak.com", 993, "ssl"), "smtp": ("mail.infomaniak.com", 465, "ssl"),
        "auth": ["password"], "help": "",
    },
    "fastmail": {
        "label": "Fastmail", "domains": ["fastmail.com", "fastmail.fm"],
        "imap": ("imap.fastmail.com", 993, "ssl"), "smtp": ("smtp.fastmail.com", 465, "ssl"),
        "auth": ["password"], "help": "Mot de passe d'application (Paramètres > Confidentialité et sécurité).",
    },
    "custom": {
        "label": "Autre (manuel)", "domains": [], "imap": ("", 993, "ssl"), "smtp": ("", 465, "ssl"),
        "auth": ["password", "oauth_google", "oauth_microsoft"], "help": "",
    },
}


def guess_provider(email: str) -> str:
    domain = email.rsplit("@", 1)[-1].lower().strip()
    for key, p in PROVIDERS.items():
        if domain in p["domains"]:
            return key
    return "custom"


def account_defaults(email: str, provider: str | None = None) -> dict:
    key = provider or guess_provider(email)
    p = PROVIDERS[key]
    username = email
    if key == "icloud":
        username = email.split("@", 1)[0]
    return {
        "provider": key, "email": email, "username": username, "label": email,
        "imap_host": p["imap"][0], "imap_port": p["imap"][1], "imap_security": p["imap"][2],
        "smtp_host": p["smtp"][0], "smtp_port": p["smtp"][1], "smtp_security": p["smtp"][2],
        "auth": p["auth"][0], "enabled": 1,
    }
