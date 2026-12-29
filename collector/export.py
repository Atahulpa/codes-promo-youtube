"""Fichiers lus par le site : un index, puis un fichier de codes par langue."""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .channels import country_of

FIELDS = ("id", "code", "brand", "brand_domain", "category", "discount", "detail", "expires", "link", "last_seen", "first_seen")
SHOWN_SOURCES = 3


def slug(name: str) -> str:
    """« L'Atelier Rose » -> « l-atelier-rose » (le site calcule la même chose)."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def public_codes(codes: list[dict], channels: dict[str, dict], cfg: dict, today: str, copies: dict[str, int] | None = None) -> list[dict]:
    """Codes à montrer : pas expirés, donnés par au moins une chaîne assez suivie."""
    markets, minimum = cfg["markets"], cfg["follow"]["min_subscribers_shown"]
    always = set(cfg.get("_always", ()))
    out = []
    for c in codes:
        if c.get("expires") and c["expires"] < today:
            continue
        ok = []
        for s in c["sources"]:
            info = channels.get(s.get("channel_id") or "", {})
            if s.get("channel_id") in always or info.get("subs") is None or info["subs"] >= minimum:
                ok.append((s, info))
        if not ok:
            continue  # seulement des chaînes minuscules : souvent des fermes à codes promo
        row = {k: c[k] for k in FIELDS if c.get(k)}
        row["countries"] = list(dict.fromkeys(country_of(s.get("lang") or c["lang"], info, markets) for s, info in ok))
        # Langue inconnue : on range le code dans le fichier que lit son pays.
        row["langs"] = list(dict.fromkeys(
            l if l in markets else next(m for m, v in markets.items() if country_of(l, info, markets) in v["countries"])
            for l, info in ((s.get("lang") or c["lang"], info) for s, info in ok)))
        row["sources"] = [{"v": s["video_id"], "t": s["title"][:110], "c": s["channel"], "i": s.get("channel_id"), "d": s["published"]}
                          for s, _ in ok[:SHOWN_SOURCES]]
        if copies and copies.get(c["id"]):
            row["copies"] = copies[c["id"]]
        out.append(row)
    return out


def export(codes: list[dict], channels: dict[str, dict], cfg: dict, folder: Path, copies: dict[str, int] | None = None) -> dict:
    now = datetime.now(timezone.utc)
    rows = public_codes(codes, channels, cfg, now.date().isoformat(), copies)
    by_lang: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        for lang in r.pop("langs"):
            by_lang[lang].append(r)
    for lang in cfg["markets"]:
        part = by_lang.get(lang, [])
        ids = {s["i"] for r in part for s in r["sources"] if s["i"]}
        people = {i: {"n": channels[i].get("name"), "s": channels[i].get("subs"), "a": (channels[i].get("avatar") or "").removeprefix("https://yt3.googleusercontent.com/") or None}
                  for i in ids if i in channels}
        write_json(folder / f"codes-{lang}.json", {"codes": part, "people": people})
    index = {
        "updated_at": now.isoformat(timespec="seconds"),
        "total": len(rows),
        "brands": len({r["brand"] for r in rows}),
        "people": len({s["c"] for r in rows for s in r["sources"]}),
        "countries": dict(Counter(x for r in rows for x in r["countries"]).most_common()),
        "markets": {lang: m["countries"] for lang, m in cfg["markets"].items()},
    }
    write_json(folder / "index.json", index)
    return index
