"""Fusion des nouveaux codes avec la base existante (data/codes.json).

Merges the new codes with the existing database (data/codes.json).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone

# Videos kept per code. LATEST_FIELDS: fields replaced by those of the most recent video.
MAX_SOURCES = 5
LATEST_FIELDS = ("discount", "detail", "link", "category", "brand", "brand_domain")


def _plain(name: str) -> str:
    """Name without accents, spaces or capitals. "?" is kept: it stands for an unknown brand."""
    return re.sub(r"[^a-z0-9?]", "", unicodedata.normalize("NFKD", name.lower()))


def _key(code: str, brand: str | None) -> str:
    """Un code est unique par marque (« MICODE » existe chez Hostinger et chez Ubigi).

    A code is unique per brand ("MICODE" exists at both Hostinger and Ubigi).
    """
    return _plain(brand or "?") + "|" + code.upper()


def _id(key: str) -> str:
    """Short, stable id: the same code always gets the same one. Changing this would lose copies, votes and
    favourites.
    """
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def harmonize(codes: list[dict]) -> None:
    """Même marque -> même nom, même site, même catégorie partout.

    « BEARS with BENEFITS » et « Bears with Benefits » viennent de deux vidéos
    différentes : on garde l'écriture la plus fréquente (à égalité, la moins criarde).

    Same brand -> same name, same site, same category everywhere.

    "BEARS with BENEFITS" and "Bears with Benefits" come from two different videos: the most frequent
    spelling is kept (when equal, the one with fewer capitals).
    """
    groups: dict[str, list[dict]] = {}
    # alias: every name or domain -> name of its group. Two entries are the same brand if they share a name
    # or a domain.
    alias: dict[str, str] = {}
    for c in codes:
        name = _key("", c["brand"])
        root = alias.get(c["brand_domain"] or name) or alias.get(name) or name
        alias.setdefault(name, root)
        if c["brand_domain"]:
            alias.setdefault(c["brand_domain"], root)
    for c in codes:
        root = alias[_key("", c["brand"])]
        # Follow the aliases to the end of the chain.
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


def refresh(codes: list[dict], book, blocked=None) -> list[dict]:
    """Repasse le dictionnaire des marques et les thèmes exclus sur les codes déjà enregistrés.

    Corriger brands.json ou config.json suffit donc à corriger toute la base, sans relire les vidéos.

    Apply the brand dictionary and the excluded topics again to the codes already saved.

    Correcting brands.json or config.json is therefore enough to correct the whole database, without reading
    the videos again.
    """
    db: dict[str, dict] = {}
    for c in codes:
        domain = c.get("brand_domain")
        if blocked and blocked.search(f'{c["brand"]} {domain or ""}'):
            continue
        if domain:
            brand = book.from_domain(domain)
            if brand is None or "." not in domain:
                continue  # raccourcisseur ou réseau social : on ne connaît pas la vraie marque
            if domain in book.by_domain:
                c.update(brand=brand.name, category=brand.category)
        elif _plain(c["brand"]) in book.not_brands:
            continue
        # Two codes that become identical after the correction are merged.
        twin = db.setdefault(_key(c["code"], c["brand"]), c)
        if twin is not c:
            known = {s["video_id"] for s in twin["sources"]}
            twin["sources"] = sorted(twin["sources"] + [s for s in c["sources"] if s["video_id"] not in known],
                                     key=lambda s: s["published"], reverse=True)[:MAX_SOURCES]
            twin["first_seen"] = min(twin["first_seen"], c["first_seen"])
            twin["last_seen"] = max(twin["last_seen"], c["last_seen"])
    return list(db.values())


def merge_offers(existing: list[dict], found: list[tuple[dict, dict]], codes: list[dict], max_age_days: int) -> list[dict]:
    """Offres sans code : une par marque et par chaîne, la plus récente. Inutile si la chaîne a aussi un code.

    Offers without a code: one per brand and channel, the most recent. Pointless if the channel also has a
    code.
    """
    db = {(o["sources"][0]["channel_id"], o["brand"]): o for o in existing}
    for offer, video in found:
        seen = video["published"][:10]
        k = (video["channel_id"], offer["brand"])
        if k in db and db[k]["last_seen"] > seen:
            continue
        first = min(seen, db[k]["first_seen"]) if k in db else seen
        db[k] = {"id": _id(f"lien|{k[0]}|{_plain(k[1])}"), **offer, "lang": video.get("lang", "xx"), "first_seen": first, "last_seen": seen,
                 "sources": [{"video_id": video["video_id"], "title": video["title"], "channel": video["channel"], "channel_id": k[0],
                              "lang": video.get("lang", "xx"), "published": seen}]}
    with_code = {(s.get("channel_id"), c["brand"]) for c in codes for s in c["sources"]}
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=max_age_days)).isoformat()
    kept = [o for k, o in db.items() if k not in with_code and o["last_seen"] >= cutoff]
    return sorted(kept, key=lambda o: (o["last_seen"], o["id"]), reverse=True)


def verify(entries: list[dict], texts: dict[str, str | None]) -> list[dict]:
    """Retire les vidéos supprimées, et celles dont le youtubeur a enlevé le code (ou le lien) de la description.

    Une vidéo absente de `texts` n'a pas pu être vérifiée : on la garde.

    Remove deleted videos, and those whose YouTuber took the code (or link) out of the description.

    A video missing from `texts` could not be checked: it is kept.
    """
    kept, lost, total = [], 0, 0
    for e in entries:
        # What must still be in the description: the code or, failing that, the link.
        proof = (e.get("code") or e["link"]).upper()
        good = [s for s in e["sources"] if s["video_id"] not in texts or proof in (texts[s["video_id"]] or "").upper()]
        total += len(e["sources"])
        lost += len(e["sources"]) - len(good)
        if good:
            newest = max(s["published"] for s in good)
            kept.append(e if len(good) == len(e["sources"]) else {**e, "sources": good, "last_seen": newest, "first_seen": min(e["first_seen"], newest)})
    # Too many losses at once: this is a breakdown, not a big clean-up.
    if total >= 50 and lost > total * .3:
        return entries  # trop de pertes d'un coup : c'est une panne, pas un grand ménage
    return kept


def merge(existing: list[dict], found: list[tuple[dict, dict]], max_age_days: int) -> list[dict]:
    """found = [(code, vidéo), ...]. Les infos de la vidéo la plus récente gagnent."""
    db = {_key(c["code"], c.get("brand")): c for c in existing}
    today = datetime.now(timezone.utc).date()

    for promo, video in found:
        k = _key(promo["code"], promo.get("brand"))
        seen = (video.get("published") or today.isoformat())[:10]
        entry = db.get(k)
        # Code never seen: create it. Otherwise complete it with the most recent information.
        if entry is None:
            entry = db[k] = {
                "id": _id(k), "code": promo["code"],
                **{f: promo.get(f) for f in LATEST_FIELDS}, "expires": promo.get("expires"),
                "lang": video.get("lang", "xx"), "score": promo["score"],
                "first_seen": seen, "last_seen": seen, "sources": [],
            }
        else:
            entry["score"] = max(entry["score"], promo["score"])
            entry["first_seen"] = min(entry["first_seen"], seen)
            newer = seen >= entry["last_seen"]
            if newer:
                entry["expires"] = promo.get("expires")
                if promo.get("discount") and promo["discount"] != entry.get("discount"):
                    entry["detail"] = None  # la condition allait avec l'ancienne réduction
            for f in LATEST_FIELDS:
                if promo.get(f) and (newer or not entry.get(f)) and not (f == "category" and promo[f] == "Autre"):
                    entry[f] = promo[f]
            entry["last_seen"] = max(entry["last_seen"], seen)
        source = {"video_id": video["video_id"], "title": video["title"], "channel": video["channel"],
                  "channel_id": video.get("channel_id"), "lang": video.get("lang", "xx"), "published": seen}
        entry["sources"] = [source, *(s for s in entry["sources"] if s["video_id"] != video["video_id"])]
        entry["sources"].sort(key=lambda s: s["published"], reverse=True)
        del entry["sources"][MAX_SOURCES:]
        entry["lang"] = entry["sources"][0].get("lang") or entry["lang"]

    # Codes not seen for max_age_days are forgotten.
    cutoff = (today - timedelta(days=max_age_days)).isoformat()
    kept = [e for e in db.values() if e["last_seen"] >= cutoff]
    harmonize(kept)
    return sorted(kept, key=lambda e: (e["last_seen"], e["score"], e["id"]), reverse=True)
