"""Contexte applicatif : base + coffre + accès authentifié aux comptes mail."""
from __future__ import annotations

from email.message import EmailMessage

from . import oauth, smtpsend
from .db import Database
from .imapconn import ImapConnection, ImapError
from .vault import Vault


class AppContext:
    def __init__(self, db: Database | None = None, vault: Vault | None = None):
        self.db = db or Database()
        self.vault = vault or Vault()

    # --- secrets ---------------------------------------------------------
    def set_password(self, account_id: int, password: str) -> None:
        self.vault.set(f"acct:{account_id}:password", password)

    def set_oauth(self, account_id: int, token: dict) -> None:
        self.vault.set(f"acct:{account_id}:oauth", token)

    def forget_account(self, account_id: int) -> None:
        self.vault.delete_prefix(f"acct:{account_id}:")
        self.db.delete_account(account_id)

    def _access_token(self, account: dict) -> str:
        key = f"acct:{account['id']}:oauth"
        tok = self.vault.get(key)
        if not tok:
            raise ImapError("Compte OAuth non autorisé : relance l'autorisation dans Comptes.")
        tok, changed = oauth.ensure_fresh(tok)
        if changed:
            self.vault.set(key, tok)
        return tok["access_token"]

    # --- IMAP ------------------------------------------------------------
    def open_imap(self, account: dict | int) -> ImapConnection:
        if isinstance(account, int):
            account = self.db.account(account) or {}
        conn = ImapConnection(account["imap_host"], account["imap_port"], account["imap_security"])
        conn.connect()
        try:
            if account["auth"].startswith("oauth"):
                conn.login_xoauth2(account["username"], self._access_token(account))
            else:
                pw = self.vault.get(f"acct:{account['id']}:password")
                if not pw:
                    raise ImapError("Mot de passe manquant pour ce compte.")
                conn.login_password(account["username"], pw)
        except Exception:
            conn.logout()
            raise
        return conn

    # --- SMTP ------------------------------------------------------------
    def send(self, account: dict | int, msg: EmailMessage) -> str:
        if isinstance(account, int):
            account = self.db.account(account) or {}
        if account["auth"].startswith("oauth"):
            return smtpsend.send(account["smtp_host"], account["smtp_port"], account["smtp_security"],
                                 account["username"] if "@" in account["username"] else account["email"],
                                 msg, oauth_token=self._access_token(account))
        pw = self.vault.get(f"acct:{account['id']}:password")
        user = account["email"] if account.get("provider") == "icloud" else account["username"]
        return smtpsend.send(account["smtp_host"], account["smtp_port"], account["smtp_security"],
                             user, msg, password=pw)

    def test_account(self, account: dict) -> tuple[bool, str]:
        try:
            with self.open_imap(account) as conn:
                folders = conn.list_folders()
                inbox = conn.select("INBOX")
            return True, f"Connexion OK : {len(folders)} dossiers, {inbox['exists']} messages dans la boîte de réception."
        except Exception as e:  # message affiché à l'utilisateur
            return False, str(e)
