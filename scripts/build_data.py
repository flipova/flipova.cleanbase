#!/usr/bin/env python3
"""Régénère src/effaceur/data/brokers.json et companies.json.

Sources (à cloner à côté du projet ou passer en arguments) :
  - delistd (MIT)              https://github.com/drumandbytes/delistd    -> data/brokers.yaml
  - datenanfragen/data (CC0)   https://github.com/datenanfragen/data      -> companies/*.json
  - scripts/brokers_fr.yaml    ajouts français maintenus dans ce dépôt

Usage :
  python scripts/build_data.py --delistd ../delistd --datenanfragen ../datenanfragen-data
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from urllib.parse import urlparse

import yaml  # pip install pyyaml (outil de build uniquement, pas une dépendance de l'appli)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "src", "effaceur", "data")

BROKER_KEYS = ("id", "name", "email", "website", "opt_out_url", "region", "category",
               "countries", "notes", "verification")
SKIP_CATEGORIES = {"church", "public body", "political party", "school"}


def domain_of(value: str | None) -> str:
    if not value:
        return ""
    if "@" in value and "://" not in value:
        return value.rsplit("@", 1)[1].lower().strip()
    host = urlparse(value if "://" in value else "https://" + value).hostname or ""
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def load_brokers(delistd_dir: str) -> list[dict]:
    items: dict[str, dict] = {}
    sources = [os.path.join(delistd_dir, "data", "brokers.yaml"),
               os.path.join(ROOT, "scripts", "brokers_fr.yaml")]
    for path in sources:
        with open(path, encoding="utf-8") as fh:
            for b in yaml.safe_load(fh)["brokers"]:
                entry = {k: b[k] for k in BROKER_KEYS if b.get(k)}
                entry["domain"] = domain_of(b.get("website")) or domain_of(b.get("email"))
                items[entry["id"]] = entry  # la liste FR écrase en cas d'id identique
    return sorted(items.values(), key=lambda x: x["name"].lower())


def load_companies(dn_dir: str) -> list[dict]:
    out = []
    for path in sorted(glob.glob(os.path.join(dn_dir, "companies", "*.json"))):
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        cats = d.get("categories", [])
        if set(cats) & SKIP_CATEGORIES:
            continue
        if not (d.get("email") or d.get("web")):
            continue
        domains = {domain_of(d.get("web")), domain_of(d.get("email"))}
        domains |= {domain_of(x) for x in d.get("runs-domains", []) or []}
        domains.discard("")
        out.append({
            "slug": d["slug"],
            "name": d["name"],
            "email": d.get("email", ""),
            "web": d.get("web", ""),
            "address": d.get("address", ""),
            "categories": cats,
            "countries": d.get("relevant-countries", []),
            "domains": sorted(domains),
            "runs": d.get("runs", []) or [],
            "webform": d.get("webform", ""),
            "needs_id": bool(d.get("needs-id-document")),
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delistd", required=True)
    ap.add_argument("--datenanfragen", required=True)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    brokers = load_brokers(a.delistd)
    companies = load_companies(a.datenanfragen)
    with open(os.path.join(OUT, "brokers.json"), "w", encoding="utf-8") as fh:
        json.dump(brokers, fh, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "companies.json"), "w", encoding="utf-8") as fh:
        json.dump(companies, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(brokers)} courtiers, {len(companies)} entreprises")


if __name__ == "__main__":
    main()
