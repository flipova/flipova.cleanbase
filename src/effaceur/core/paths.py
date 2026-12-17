"""Emplacement des données de l'application, sur toutes les plateformes."""
from __future__ import annotations

import os
import sys

from effaceur import APP_NAME


def data_dir() -> str:
    """Dossier privé de l'appli.

    Ordre : $EFFACEUR_HOME (tests, portable) -> $FLET_APP_STORAGE_DATA (défini par
    `flet build` sur Windows/macOS/Linux/Android) -> dossier standard de l'OS.
    """
    path = os.environ.get("EFFACEUR_HOME") or os.environ.get("FLET_APP_STORAGE_DATA")
    if not path:
        home = os.path.expanduser("~")
        if sys.platform.startswith("win"):
            path = os.path.join(os.environ.get("APPDATA", home), APP_NAME)
        elif sys.platform == "darwin":
            path = os.path.join(home, "Library", "Application Support", APP_NAME)
        else:
            base = os.environ.get("XDG_DATA_HOME", os.path.join(home, ".local", "share"))
            path = os.path.join(base, APP_NAME.lower())
    os.makedirs(path, exist_ok=True)
    return path


def db_path() -> str:
    return os.path.join(data_dir(), "effaceur.sqlite3")


def vault_path() -> str:
    return os.path.join(data_dir(), "coffre.json")


def exports_dir() -> str:
    path = os.path.join(data_dir(), "exports")
    os.makedirs(path, exist_ok=True)
    return path


def package_data(name: str) -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", name)
