"""Fusion des nouveaux codes avec la base existante (site/data/codes.json)."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone

MAX_SOURCES = 8


def _key(code: str, brand: str | None, domain: str | None) -> str:
    b = (domain or re.sub(r"[^a-z0-9]", "", (brand or "").lower()) or "?")
    return f"{b}|{code.upper()}"


def _id(key: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def merge(existing: list[dict], found: list[tuple[dict, dict]], max_age_days: int) -> list[dict]:
    """found = [(promo_code_dict, video_dict), ...]"""
    db = {_key(c["code"], c.get("brand"), c.get("brand_domain")): c for c in existing}

    for promo, video in found:
        k = _key(promo["code"], promo.get("brand"), promo.get("brand_domain"))
        seen = (video.get("published") or datetime.now(timezone.utc).isoformat())[:10]
        src = {
            "video_id": video["video_id"],
            "title": video["title"],
            "channel": video["channel"],
            "published": seen,
        }
        entry = db.get(k)
        if entry is None:
            entry = db[k] = {
                "id": _id(k),
                "code": promo["code"],
                "brand": promo.get("brand"),
                "brand_domain": promo.get("brand_domain"),
                "category": promo.get("category", "Autre"),
                "discount": promo.get("discount"),
                "link": promo.get("link"),
                "score": promo["score"],
                "first_seen": seen,
                "last_seen": seen,
                "sources": [],
            }
        else:
            entry["score"] = max(entry["score"], promo["score"])
            entry["first_seen"] = min(entry["first_seen"], seen)
            if seen >= entry["last_seen"]:
                entry["last_seen"] = seen
                # Les infos de la vidéo la plus récente gagnent.
                for f in ("discount", "link"):
                    if promo.get(f):
                        entry[f] = promo[f]
        if not any(s["video_id"] == src["video_id"] for s in entry["sources"]):
            entry["sources"].append(src)
        entry["sources"].sort(key=lambda s: s["published"], reverse=True)
        del entry["sources"][MAX_SOURCES:]

    cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).date().isoformat()
    kept = [e for e in db.values() if e["last_seen"] >= cutoff]
    kept.sort(key=lambda e: (e["last_seen"], e["score"]), reverse=True)
    return kept
