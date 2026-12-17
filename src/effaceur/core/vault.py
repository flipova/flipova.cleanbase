"""Coffre chiffré pour les mots de passe et jetons OAuth.

Clé dérivée du mot de passe maître avec scrypt, chiffrement Fernet (AES-128-CBC + HMAC-SHA256).
Rien n'est jamais écrit en clair ; le mot de passe maître n'est pas stocké.
"""
from __future__ import annotations

import base64
import json
import os
import threading
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from . import paths

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
_CHECK = b"effaceur-ok"


class VaultError(Exception):
    pass


def _derive(password: str, salt: bytes) -> bytes:
    import hashlib

    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R,
                         p=SCRYPT_P, maxmem=128 * 1024 * 1024, dklen=32)
    return base64.urlsafe_b64encode(key)


class Vault:
    def __init__(self, path: str | None = None):
        self.path = path or paths.vault_path()
        self._fernet: Fernet | None = None
        self._data: dict[str, Any] = {}
        self._salt: bytes = b""
        self._lock = threading.RLock()

    # --- état -----------------------------------------------------------
    def exists(self) -> bool:
        return os.path.exists(self.path)

    @property
    def unlocked(self) -> bool:
        return self._fernet is not None

    def create(self, password: str) -> None:
        if len(password) < 8:
            raise VaultError("Le mot de passe maître doit faire au moins 8 caractères.")
        with self._lock:
            self._salt = os.urandom(16)
            self._fernet = Fernet(_derive(password, self._salt))
            self._data = {}
            self.save()

    def unlock(self, password: str) -> bool:
        with self._lock:
            with open(self.path, encoding="utf-8") as fh:
                blob = json.load(fh)
            salt = base64.b64decode(blob["salt"])
            f = Fernet(_derive(password, salt))
            try:
                if f.decrypt(blob["check"].encode()) != _CHECK:
                    return False
                self._data = json.loads(f.decrypt(blob["data"].encode()))
            except InvalidToken:
                return False
            self._fernet, self._salt = f, salt
            return True

    def lock(self) -> None:
        with self._lock:
            self._fernet = None
            self._data = {}

    def change_password(self, new_password: str) -> None:
        self._require()
        data = dict(self._data)
        self.create(new_password)
        self._data = data
        self.save()

    # --- accès ----------------------------------------------------------
    def _require(self) -> Fernet:
        if self._fernet is None:
            raise VaultError("Coffre verrouillé.")
        return self._fernet

    def get(self, key: str, default: Any = None) -> Any:
        self._require()
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._require()
            self._data[key] = value
            self.save()

    def delete_prefix(self, prefix: str) -> None:
        with self._lock:
            self._require()
            for k in [k for k in self._data if k.startswith(prefix)]:
                del self._data[k]
            self.save()

    def save(self) -> None:
        f = self._require()
        blob = {
            "version": 1,
            "kdf": {"name": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P},
            "salt": base64.b64encode(self._salt).decode(),
            "check": f.encrypt(_CHECK).decode(),
            "data": f.encrypt(json.dumps(self._data).encode()).decode(),
        }
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(blob, fh)
        os.replace(tmp, self.path)
