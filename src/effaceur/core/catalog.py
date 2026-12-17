"""Catalogues embarqués : courtiers en données et entreprises (contacts RGPD)."""
from __future__ import annotations

import json
from functools import lru_cache

from . import mailparse, paths

FRENCH_TLDS = (".fr",)


@lru_cache(maxsize=1)
def brokers() -> list[dict]:
    with open(paths.package_data("brokers.json"), encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def companies() -> list[dict]:
    with open(paths.package_data("companies.json"), encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def company_by_domain() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for c in companies():
        for d in c["domains"]:
            out.setdefault(mailparse.root_domain(d), c)
    return out


@lru_cache(maxsize=1)
def broker_by_domain() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for b in brokers():
        if b.get("domain"):
            out.setdefault(mailparse.root_domain(b["domain"]), b)
        if b.get("email"):
            out.setdefault(mailparse.root_domain(mailparse.domain_of(b["email"])), b)
    return out


def broker(broker_id: str) -> dict | None:
    return next((b for b in brokers() if b["id"] == broker_id), None)


def company(slug: str) -> dict | None:
    return next((c for c in companies() if c["slug"] == slug), None)


def filter_brokers(country: str = "FR", regions: list[str] | None = None, search: str = "",
                   categories_excluded: list[str] | None = None, with_email_only: bool = False) -> list[dict]:
    out = []
    s = search.lower().strip()
    for b in brokers():
        if b.get("countries") and country and country.upper() not in [c.upper() for c in b["countries"]]:
            continue
        if regions and b.get("region") not in regions:
            continue
        if categories_excluded and b.get("category") in categories_excluded:
            continue
        if with_email_only and not b.get("email"):
            continue
        if s and s not in b["name"].lower() and s not in (b.get("domain") or "") and s not in b["id"]:
            continue
        out.append(b)
    # UE d'abord, puis global, puis US
    order = {"eu": 0, "global": 1, "us": 2}
    return sorted(out, key=lambda b: (order.get(b.get("region", ""), 3), b["name"].lower()))


def preferred_lang(domain: str, email: str = "", countries: list[str] | None = None) -> str:
    dom = (domain or mailparse.domain_of(email)).lower()
    if dom.endswith(FRENCH_TLDS) or mailparse.domain_of(email).endswith(FRENCH_TLDS):
        return "fr"
    if countries and [c.upper() for c in countries] == ["FR"]:
        return "fr"
    return "en"
