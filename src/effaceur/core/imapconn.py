"""Connexion IMAP robuste au-dessus d'imaplib (bibliothèque standard).

Tout passe par les UID (stables) et par des lots, pour fonctionner sur des boîtes
de plusieurs dizaines de milliers de messages.
"""
from __future__ import annotations

import email
import imaplib
import re
import socket
import ssl
from dataclasses import dataclass
from typing import Callable, Iterator

from . import mailparse

imaplib._MAXLINE = 10_000_000  # certaines réponses LIST/FETCH sont très longues

HEADER_FIELDS = ("FROM", "TO", "SUBJECT", "DATE", "MESSAGE-ID", "LIST-UNSUBSCRIBE",
                 "LIST-UNSUBSCRIBE-POST", "CONTENT-TYPE", "IN-REPLY-TO", "REFERENCES")

SPECIAL_FLAGS = {
    "\\trash": "trash", "\\junk": "junk", "\\sent": "sent", "\\drafts": "drafts",
    "\\archive": "archive", "\\all": "all", "\\flagged": "flagged", "\\important": "important",
}
# Repli quand le serveur n'annonce pas SPECIAL-USE (noms FR/EN courants)
SPECIAL_NAMES = {
    "trash": ["trash", "corbeille", "deleted items", "deleted messages", "éléments supprimés",
              "[gmail]/trash", "[gmail]/corbeille", "inbox.trash", "papierkorb"],
    "junk": ["junk", "spam", "courrier indésirable", "pourriel", "bulk mail", "[gmail]/spam",
             "junk e-mail", "inbox.junk", "inbox.spam", "indésirables"],
    "sent": ["sent", "envoyés", "messages envoyés", "sent items", "sent messages",
             "éléments envoyés", "[gmail]/sent mail", "[gmail]/messages envoyés", "inbox.sent"],
    "drafts": ["drafts", "brouillons", "[gmail]/drafts", "[gmail]/brouillons", "inbox.drafts"],
    "archive": ["archive", "archives", "inbox.archive"],
}

_LIST_RE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.+)$')
_UID_RE = re.compile(rb"UID (\d+)")
_SIZE_RE = re.compile(rb"RFC822\.SIZE (\d+)")
_FLAGS_RE = re.compile(rb"FLAGS \(([^)]*)\)")


class ImapError(Exception):
    pass


@dataclass
class Folder:
    name: str           # nom brut, à renvoyer tel quel au serveur
    display: str        # nom lisible (UTF-7 décodé)
    flags: list[str]
    delimiter: str
    special: str = ""

    @property
    def selectable(self) -> bool:
        return "\\noselect" not in [f.lower() for f in self.flags]


def quote(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def uid_set(uids: list[int]) -> str:
    """[1,2,3,7,9,10] -> '1:3,7,9:10'"""
    if not uids:
        return ""
    uids = sorted(set(int(u) for u in uids))
    parts, start, prev = [], uids[0], uids[0]
    for u in uids[1:]:
        if u == prev + 1:
            prev = u
            continue
        parts.append(f"{start}:{prev}" if start != prev else str(start))
        start = prev = u
    parts.append(f"{start}:{prev}" if start != prev else str(start))
    return ",".join(parts)


def chunked_uid_sets(uids: list[int], max_len: int = 4000, max_count: int = 1000) -> Iterator[list[int]]:
    batch: list[int] = []
    for u in sorted(set(uids)):
        batch.append(u)
        if len(batch) >= max_count or len(uid_set(batch)) > max_len:
            yield batch
            batch = []
    if batch:
        yield batch


def parse_list_line(line: bytes | str) -> Folder | None:
    if isinstance(line, bytes):
        line = line.decode("utf-8", "replace")
    m = _LIST_RE.match(line.strip())
    if not m:
        return None
    flags = m.group("flags").split()
    delim = m.group("delim")
    delim = "" if delim == "NIL" else delim.strip('"')
    name = m.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    special = ""
    for f in flags:
        if f.lower() in SPECIAL_FLAGS:
            special = SPECIAL_FLAGS[f.lower()]
            break
    if name.upper() == "INBOX":
        special = "inbox"
    return Folder(name=name, display=mailparse.imap_utf7_decode(name), flags=flags,
                  delimiter=delim, special=special)


def _guess_special(folders: list[Folder]) -> None:
    taken = {f.special for f in folders if f.special}
    for kind, names in SPECIAL_NAMES.items():
        if kind in taken:
            continue
        for f in folders:
            if not f.special and f.display.lower() in names:
                f.special = kind
                break


class ImapConnection:
    def __init__(self, host: str, port: int = 993, security: str = "ssl", timeout: int = 60):
        self.host, self.port, self.security, self.timeout = host, int(port), security, timeout
        self.conn: imaplib.IMAP4 | None = None
        self.capabilities: set[str] = set()
        self.selected: str | None = None
        self._folders: list[Folder] | None = None

    # --- connexion -------------------------------------------------------
    def connect(self) -> None:
        ctx = ssl.create_default_context()
        try:
            if self.security == "ssl":
                self.conn = imaplib.IMAP4_SSL(self.host, self.port, ssl_context=ctx, timeout=self.timeout)
            else:
                self.conn = imaplib.IMAP4(self.host, self.port, timeout=self.timeout)
                if self.security == "starttls":
                    self.conn.starttls(ssl_context=ctx)
        except (OSError, socket.timeout, imaplib.IMAP4.error, ssl.SSLError) as e:
            raise ImapError(f"Connexion impossible à {self.host}:{self.port} ({e})") from e
        self._refresh_caps()

    def _refresh_caps(self) -> None:
        assert self.conn
        typ, data = self.conn.capability()
        if typ == "OK" and data and data[0]:
            self.capabilities = {c.upper() for c in data[0].decode().split()}

    def login_password(self, username: str, password: str) -> None:
        assert self.conn
        try:
            self.conn.login(username, password)
        except imaplib.IMAP4.error as e:
            raise ImapError(f"Identifiants refusés par le serveur : {e}") from e
        self._refresh_caps()

    def login_xoauth2(self, username: str, access_token: str) -> None:
        assert self.conn
        auth = f"user={username}\x01auth=Bearer {access_token}\x01\x01".encode()
        try:
            self.conn.authenticate("XOAUTH2", lambda _: auth)
        except imaplib.IMAP4.error as e:
            raise ImapError(f"Jeton OAuth refusé : {e}") from e
        self._refresh_caps()

    def logout(self) -> None:
        if self.conn is None:
            return
        try:
            if self.selected:
                self.conn.close()
        except Exception:
            pass
        try:
            self.conn.logout()
        except Exception:
            pass
        self.conn = None
        self.selected = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.logout()

    def _check(self, typ: str, data, what: str):
        if typ != "OK":
            detail = b" ".join(d for d in data if isinstance(d, bytes)).decode("utf-8", "replace") if data else ""
            raise ImapError(f"{what} : {detail or typ}")
        return data

    # --- dossiers --------------------------------------------------------
    def list_folders(self, refresh: bool = False) -> list[Folder]:
        if self._folders is not None and not refresh:
            return self._folders
        assert self.conn
        folders: list[Folder] = []
        if "SPECIAL-USE" in self.capabilities:
            typ, data = self.conn._simple_command("LIST", '""', '"*"', "RETURN", "(SPECIAL-USE)")
            typ, data = self.conn._untagged_response(typ, data, "LIST")
        else:
            typ, data = self.conn.list()
        self._check(typ, data, "Liste des dossiers")
        for item in data or []:
            if item is None:
                continue
            if isinstance(item, tuple):  # nom transmis en littéral {n}
                head = item[0].decode("utf-8", "replace")
                head = re.sub(r"\{\d+\}$", "", head).strip()
                name = item[1].decode("utf-8", "replace")
                f = parse_list_line(f'{head} "{name}"')
            elif isinstance(item, bytes) and item.strip() == b")":
                continue
            else:
                f = parse_list_line(item)
            if f:
                folders.append(f)
        _guess_special(folders)
        self._folders = folders
        return folders

    def special_folder(self, kind: str) -> str | None:
        for f in self.list_folders():
            if f.special == kind:
                return f.name
        return None

    def create_folder(self, name: str) -> None:
        assert self.conn
        typ, data = self.conn.create(quote(mailparse.imap_utf7_encode(name)))
        if typ != "OK" and b"exist" not in b" ".join(d for d in data if isinstance(d, bytes)).lower():
            raise ImapError(f"Création du dossier {name} impossible")
        self._folders = None

    def select(self, folder: str, readonly: bool = True) -> dict:
        assert self.conn
        typ, data = self.conn.select(quote(folder), readonly=readonly)
        self._check(typ, data, f"Ouverture de {folder}")
        self.selected = folder
        exists = int(data[0]) if data and data[0] else 0
        uv = self.conn.untagged_responses.get("UIDVALIDITY", [b"0"])
        try:
            uidvalidity = int(uv[-1])
        except (ValueError, TypeError):
            uidvalidity = 0
        return {"exists": exists, "uidvalidity": uidvalidity}

    # --- recherche / lecture --------------------------------------------
    def search(self, *criteria: str) -> list[int]:
        assert self.conn
        crit = criteria or ("ALL",)
        typ, data = self.conn.uid("SEARCH", *crit)
        self._check(typ, data, "Recherche")
        return [int(x) for x in (data[0] or b"").split()]

    def fetch_headers(self, uids: list[int], progress: Callable[[int], None] | None = None) -> Iterator[dict]:
        """Rend un dict par message : uid, size, flags, en-têtes analysés."""
        assert self.conn
        items = f"(UID RFC822.SIZE FLAGS BODY.PEEK[HEADER.FIELDS ({' '.join(HEADER_FIELDS)})])"
        done = 0
        for batch in chunked_uid_sets(uids, max_count=500):
            typ, data = self.conn.uid("FETCH", uid_set(batch), items)
            self._check(typ, data, "Lecture des en-têtes")
            data = data or []
            for i, part in enumerate(data):
                if not isinstance(part, tuple) or len(part) < 2:
                    continue
                meta, raw = part[0], part[1] or b""
                # certains serveurs (Exchange…) placent UID/FLAGS après le littéral
                nxt = data[i + 1] if i + 1 < len(data) else None
                if isinstance(nxt, bytes):
                    meta = meta + b" " + nxt
                m = _UID_RE.search(meta)
                if not m:
                    continue
                size = _SIZE_RE.search(meta)
                flags = _FLAGS_RE.search(meta)
                yield build_record(int(m.group(1)), int(size.group(1)) if size else 0,
                                   flags.group(1).decode() if flags else "", raw)
            done += len(batch)
            if progress:
                progress(done)

    def fetch_raw(self, uid: int) -> bytes:
        assert self.conn
        typ, data = self.conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
        self._check(typ, data, "Lecture du message")
        for part in data or []:
            if isinstance(part, tuple):
                return part[1]
        return b""

    def fetch_text(self, uid: int, limit: int = 4000) -> str:
        msg = email.message_from_bytes(self.fetch_raw(uid))
        return message_text(msg)[:limit]

    # --- actions ---------------------------------------------------------
    def _expunge(self, uids: list[int]) -> None:
        assert self.conn
        if "UIDPLUS" in self.capabilities:
            self.conn.uid("EXPUNGE", uid_set(uids))
        else:
            self.conn.expunge()

    def store_flags(self, uids: list[int], flags: str, add: bool = True) -> int:
        assert self.conn
        n = 0
        for batch in chunked_uid_sets(uids):
            typ, data = self.conn.uid("STORE", uid_set(batch), "+FLAGS.SILENT" if add else "-FLAGS.SILENT",
                                      f"({flags})")
            self._check(typ, data, "Modification des drapeaux")
            n += len(batch)
        return n

    def copy(self, uids: list[int], dest: str) -> int:
        assert self.conn
        n = 0
        for batch in chunked_uid_sets(uids):
            typ, data = self.conn.uid("COPY", uid_set(batch), quote(dest))
            self._check(typ, data, f"Copie vers {dest}")
            n += len(batch)
        return n

    def move(self, uids: list[int], dest: str) -> int:
        assert self.conn
        n = 0
        for batch in chunked_uid_sets(uids):
            if "MOVE" in self.capabilities:
                typ, data = self.conn.uid("MOVE", uid_set(batch), quote(dest))
                self._check(typ, data, f"Déplacement vers {dest}")
            else:
                typ, data = self.conn.uid("COPY", uid_set(batch), quote(dest))
                self._check(typ, data, f"Copie vers {dest}")
                self.conn.uid("STORE", uid_set(batch), "+FLAGS.SILENT", r"(\Deleted)")
                self._expunge(batch)
            n += len(batch)
        return n

    def delete(self, uids: list[int], permanent: bool = False) -> int:
        """Corbeille par défaut ; suppression définitive si demandé ou si déjà dans la corbeille."""
        trash = self.special_folder("trash")
        if not permanent and trash and self.selected != trash:
            return self.move(uids, trash)
        n = 0
        for batch in chunked_uid_sets(uids):
            self.store_flags(batch, r"\Deleted", add=True)
            self._expunge(batch)
            n += len(batch)
        return n

    def append(self, folder: str, raw: bytes, flags: str = "") -> None:
        assert self.conn
        typ, data = self.conn.append(quote(folder), f"({flags})" if flags else None, None, raw)
        self._check(typ, data, f"Ajout dans {folder}")


def build_record(uid: int, size: int, flags: str, raw_headers: bytes) -> dict:
    msg = email.message_from_bytes(raw_headers)
    from_name, from_addr = mailparse.parse_address(msg.get("From", ""))
    _, to_addr = mailparse.parse_address(msg.get("To", ""))
    subject = mailparse.decode_str(msg.get("Subject", ""))
    date_ts = mailparse.parse_date(msg.get("Date"))
    msgid = (msg.get("Message-ID") or "").strip()
    unsub = mailparse.parse_list_unsubscribe(msg.get("List-Unsubscribe"))
    ctype = (msg.get("Content-Type") or "").lower()
    return {
        "uid": uid, "size": size, "flags": flags, "msgid": msgid,
        "from_name": from_name, "from_addr": from_addr,
        "from_domain": mailparse.root_domain(mailparse.domain_of(from_addr)),
        "to_addr": to_addr, "subject": subject, "date_ts": date_ts,
        "list_unsub": " ".join(unsub),
        "one_click": int(mailparse.is_one_click(msg.get("List-Unsubscribe-Post")) and
                         any(u.startswith("http") for u in unsub)),
        "has_attach": int("multipart/mixed" in ctype),
        "in_reply_to": (msg.get("In-Reply-To") or "").strip(),
        "references": (msg.get("References") or "").strip(),
        "fingerprint": mailparse.fingerprint(msgid, from_addr, subject, date_ts, size),
    }


def message_text(msg: email.message.Message) -> str:
    """Texte brut lisible d'un message (text/plain sinon HTML nettoyé)."""
    plain, html = [], []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        (html if part.get_content_type() == "text/html" else plain).append(text)
    if plain:
        return "\n".join(plain).strip()
    raw = "\n".join(html)
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    import html as _html
    return re.sub(r"[ \t\r\f\v]+", " ", _html.unescape(raw)).strip()
