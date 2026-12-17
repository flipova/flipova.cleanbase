"""Analyse d'en-têtes : expéditeur, domaine, List-Unsubscribe, dates, UTF-7 IMAP."""
from __future__ import annotations

import base64
import hashlib
import re
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime

# Suffixes à deux niveaux les plus courants (pour regrouper par domaine "racine")
_SECOND_LEVEL = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "co.jp", "co.nz", "com.br",
    "com.mx", "co.in", "com.tr", "co.za", "com.cn", "com.hk", "com.sg", "co.kr", "gouv.fr",
    "asso.fr", "com.es", "com.ar", "com.pl", "co.il",
}


def decode_str(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    try:
        return str(make_header(decode_header(value))).strip()
    except Exception:  # en-têtes mal formés : on garde la valeur brute
        return value.strip()


def parse_address(value: str) -> tuple[str, str]:
    """Retourne (nom affiché, adresse en minuscules)."""
    decoded = decode_str(value)
    pairs = getaddresses([decoded])
    if not pairs:
        return "", ""
    name, addr = pairs[0]
    return name.strip().strip('"'), addr.strip().lower()


def domain_of(addr: str) -> str:
    return addr.rsplit("@", 1)[1].lower() if "@" in addr else ""


def root_domain(domain: str) -> str:
    """mail.news.exemple.fr -> exemple.fr ; shop.example.co.uk -> example.co.uk"""
    parts = [p for p in domain.lower().strip(".").split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    if ".".join(parts[-2:]) in _SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def parse_date(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(decode_str(value)).timestamp()
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


_UNSUB_RE = re.compile(r"<([^>]+)>")


def parse_list_unsubscribe(value: str | None) -> list[str]:
    """`<mailto:x@y?subject=unsub>, <https://...>` -> ['mailto:...', 'https://...']"""
    if not value:
        return []
    value = re.sub(r"\s+", "", decode_str(value))
    found = _UNSUB_RE.findall(value)
    if not found and value.lower().startswith(("http", "mailto:")):
        found = [value]
    return [u for u in found if u.lower().startswith(("http://", "https://", "mailto:"))]


def is_one_click(post_header: str | None) -> bool:
    return bool(post_header) and "list-unsubscribe=one-click" in post_header.lower().replace(" ", "")


def fingerprint(msgid: str, from_addr: str, subject: str, date_ts: float | None, size: int) -> str:
    """Empreinte pour repérer les doublons : Message-ID s'il existe, sinon méta-données."""
    if msgid:
        base = "id:" + msgid.strip().lower()
    else:
        base = f"meta:{from_addr}|{subject}|{int(date_ts or 0)}|{size}"
    return hashlib.sha1(base.encode("utf-8", "replace")).hexdigest()


# --- UTF-7 modifié (RFC 3501 §5.1.3) pour les noms de dossiers -----------
def imap_utf7_decode(name: str) -> str:
    out, i = [], 0
    while i < len(name):
        c = name[i]
        if c == "&":
            j = name.find("-", i)
            if j == -1:
                out.append(name[i:])
                break
            chunk = name[i + 1:j]
            if chunk == "":
                out.append("&")
            else:
                b64 = chunk.replace(",", "/")
                b64 += "=" * (-len(b64) % 4)
                try:
                    out.append(base64.b64decode(b64).decode("utf-16-be"))
                except Exception:
                    out.append(name[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def imap_utf7_encode(name: str) -> str:
    out, buf = [], []

    def flush():
        if buf:
            raw = "".join(buf).encode("utf-16-be")
            out.append("&" + base64.b64encode(raw).decode().rstrip("=").replace("/", ",") + "-")
            buf.clear()

    for c in name:
        if 0x20 <= ord(c) <= 0x7E:
            flush()
            out.append("&-" if c == "&" else c)
        else:
            buf.append(c)
    flush()
    return "".join(out)
