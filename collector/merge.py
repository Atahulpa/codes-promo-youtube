"""Fusion des nouveaux codes avec la base existante (site/data/codes.json)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone

MAX_SOURCES = 5
LATEST_FIELDS = ("discount", "link", "category", "brand", "brand_domain")


def _key(code: str, brand: str | None) -> str:
    """Un code est unique par marque (« MICODE » existe chez Hostinger et chez Ubigi)."""
    plain = unicodedata.normalize("NFKD", (brand or "?").lower())
    return re.sub(r"[^a-z0-9?]", "", plain) + "|" + code.upper()


def _id(key: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def harmonize(codes: list[dict]) -> None:
    """Même marque -> même nom, même site, même catégorie partout.

    « BEARS with BENEFITS » et « Bears with Benefits » viennent de deux vidéos
    différentes : on garde l'écriture la plus fréquente (à égalité, la moins criarde).
    """
    groups: dict[str, list[dict]] = {}
    alias: dict[str, str] = {}
    for c in codes:
        name = _key("", c["brand"])
        root = alias.get(c["brand_domain"] or name) or alias.get(name) or name
        alias.setdefault(name, root)
        if c["brand_domain"]:
            alias.setdefault(c["brand_domain"], root)
    for c in codes:
        root = alias[_key("", c["brand"])]
        while alias.get(root, root) != root:
            root = alias[root]
        groups.setdefault(root, []).append(c)
    for group in groups.values():
        names = Counter(c["brand"] for c in group)
        name = max(names, key=lambda n: (names[n], not n.isupper(), " " in n, -sum(ch.isupper() for ch in n), n))
        domains = Counter(c["brand_domain"] for c in group if c["brand_domain"])
        cats = Counter(c["category"] for c in group if c["category"] != "Autre")
        for c in group:
            c["brand"] = name
            c["brand_domain"] = c["brand_domain"] or (domains.most_common(1)[0][0] if domains else None)
            c["category"] = cats.most_common(1)[0][0] if cats else "Autre"


def merge(existing: list[dict], found: list[tuple[dict, dict]], max_age_days: int) -> list[dict]:
    """found = [(code, vidéo), ...]. Les infos de la vidéo la plus récente gagnent."""
    db = {_key(c["code"], c.get("brand")): c for c in existing}
    today = datetime.now(timezone.utc).date()

    for promo, video in found:
        k = _key(promo["code"], promo.get("brand"))
        seen = (video.get("published") or today.isoformat())[:10]
        entry = db.get(k)
        if entry is None:
            entry = db[k] = {
                "id": _id(k), "code": promo["code"],
                **{f: promo.get(f) for f in LATEST_FIELDS},
                "lang": video.get("lang", "xx"), "score": promo["score"],
                "first_seen": seen, "last_seen": seen, "sources": [],
            }
        else:
            entry["score"] = max(entry["score"], promo["score"])
            entry["first_seen"] = min(entry["first_seen"], seen)
            newer = seen >= entry["last_seen"]
            for f in LATEST_FIELDS:
                if promo.get(f) and (newer or not entry.get(f)) and not (f == "category" and promo[f] == "Autre"):
                    entry[f] = promo[f]
            entry["last_seen"] = max(entry["last_seen"], seen)
            if video.get("lang") == "fr":
                entry["lang"] = "fr"
        if all(s["video_id"] != video["video_id"] for s in entry["sources"]):
            entry["sources"].append({
                "video_id": video["video_id"], "title": video["title"],
                "channel": video["channel"], "published": seen,
            })
        entry["sources"].sort(key=lambda s: s["published"], reverse=True)
        del entry["sources"][MAX_SOURCES:]

    cutoff = (today - timedelta(days=max_age_days)).isoformat()
    kept = [e for e in db.values() if e["last_seen"] >= cutoff]
    harmonize(kept)
    return sorted(kept, key=lambda e: (e["last_seen"], e["score"], e["id"]), reverse=True)
