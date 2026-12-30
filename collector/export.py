"""Fichiers lus par le site : un index, puis un fichier de codes par langue.

Files read by the site: an index, then one file of codes per language (site/data/).
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .channels import country_of

# Fields sent to the site. To show another one, add it here and use it in ticket() (site/app.js).
FIELDS = ("id", "code", "brand", "brand_domain", "category", "discount", "detail", "expires", "link", "last_seen", "first_seen")
SHOWN_SOURCES = 3
# Below that, a single visitor could decide for everyone.
MIN_VOTES = 3  # en dessous, un seul visiteur pourrait décider pour tout le monde
ABOUT = Path(__file__).with_name("about.json")  # une phrase par marque, écrite à la main


def slug(name: str) -> str:
    """« L'Atelier Rose » -> « l-atelier-rose » (le site calcule la même chose).

    "L'Atelier Rose" -> "l-atelier-rose". The site computes the same thing (slug in app.js): change both
    together.
    """
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


_FIRST = r"(?:first|1st|erste[nr]?|primer[ao]?|primeir[ao]|prim[oa]|eerste|pierwsze)"
_BUY = r"(?:orders?|purchase|bestellung|einkauf|pedido|compra|ordine|acquisto|bestelling|aankoop|zakupy|zam[óo]wienie)"
# Pattern of a foreign condition -> French sentence. To translate another one, add a line to the list at the
# end.
_TRANSLATIONS = [(re.compile(rf"(?i)^(?:on\s+|auf\s+|en\s+|sul\s+|sulla\s+|na\s+|em\s+|op\s+)?(?:all\s+|the\s+|your\s+|you\s+|deine\s+|eure\s+|die\s+|tu\s+|tuo\s+|vuestr[oa]\s+|sua\s+|je\s+|jouw\s+|toda\s+|entire\s+|any\s+)*{p}[.! ]*$"), fr) for p, fr in (
    (rf"{_FIRST}\s+{_BUY}", "sur ta première commande"), (rf"{_FIRST}\s+box", "sur ta première box"), (rf"next\s+{_BUY}", "sur ta prochaine commande"),
    (rf"{_FIRST}\s+month", "sur ton premier mois"), (rf"{_FIRST}\s+year.*", "sur ta première année"), (_BUY, "sur ta commande"),
    (r"(?:everything|sitewide|alles|todo|tutto|tudo|wszystko|ca[łl]y\s+asortyment|gesamte\s+sortiment|entire\s+site)", "sur tout le site"),
    (r"(?:web|tienda|tutto\s+il\s+sito|todo\s+el\s+sitio|site\s+todo|todo\s+o\s+site)", "sur tout le site"),
)]


def in_french(detail: str) -> str:
    """« your first order » -> « sur ta première commande » (le reste est laissé tel quel).

    "your first order" -> "sur ta première commande" (anything else is left as it is).
    """
    return next((fr for pat, fr in _TRANSLATIONS if pat.match(detail)), detail)


def write_json(path: Path, data) -> None:
    """Compact JSON, written in one go."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def public_codes(codes: list[dict], channels: dict[str, dict], cfg: dict, today: str, copies: dict[str, int] | None = None,
                 votes: dict[str, list[int]] | None = None) -> list[dict]:
    """Codes à montrer : pas expirés, donnés par au moins une chaîne assez suivie.

    Codes to show: not expired, given by at least one channel with enough followers.
    """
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
            # Only tiny channels: often coupon farms.
            continue  # seulement des chaînes minuscules : souvent des fermes à codes promo
        row = {k: c[k] for k in FIELDS if c.get(k)}
        if row.get("detail"):
            row["detail"] = in_french(row["detail"])
        row["countries"] = list(dict.fromkeys(country_of(s.get("lang") or c["lang"], info, markets) for s, info in ok))
        # Langue inconnue : on range le code dans le fichier que lit son pays.
        # Unknown language: the code goes into the file read by its country.
        row["langs"] = list(dict.fromkeys(
            l if l in markets else next(m for m, v in markets.items() if country_of(l, info, markets) in v["countries"])
            for l, info in ((s.get("lang") or c["lang"], info) for s, info in ok)))
        # Short names to keep the file light: v = video, t = title, c = channel, i = channel id, d = date.
        # app.js turns them back into full names (prepare).
        row["sources"] = [{"v": s["video_id"], "t": s["title"][:110], "c": s["channel"], "i": s.get("channel_id"), "d": s["published"]}
                          for s, _ in ok[:SHOWN_SOURCES]]
        if copies and copies.get(c["id"]):
            row["copies"] = copies[c["id"]]
        if votes and sum(votes.get(c["id"], ())) >= MIN_VOTES:
            row["votes"] = votes[c["id"]]  # [ça marche, ça ne marche pas] sur 30 jours
        out.append(row)
    return out


def export(codes: list[dict], channels: dict[str, dict], cfg: dict, folder: Path, copies: dict[str, int] | None = None,
           offers: list[dict] = (), votes: dict[str, list[int]] | None = None) -> dict:
    """Write site/data/index.json and codes-<language>.json, and return the index."""
    now = datetime.now(timezone.utc)
    rows = public_codes(codes, channels, cfg, now.date().isoformat(), copies, votes)
    by_lang: dict[str, list[dict]] = defaultdict(list)
    links: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        for lang in r.pop("langs"):
            by_lang[lang].append(r)
    offer_rows = public_codes(offers, channels, cfg, now.date().isoformat(), copies, votes)
    for r in offer_rows:
        for lang in r.pop("langs"):
            links[lang].append(r)
    about = json.loads(ABOUT.read_text(encoding="utf-8"))
    for lang in cfg["markets"]:
        part = by_lang.get(lang, [])
        ids = {s["i"] for r in [*part, *links.get(lang, [])] for s in r["sources"] if s["i"]}
        # n = name, s = subscribers, a = photo.
        people = {i: {"n": channels[i].get("name"), "s": channels[i].get("subs"), "a": (channels[i].get("avatar") or "").removeprefix("https://yt3.googleusercontent.com/") or None}
                  for i in ids if i in channels}
        write_json(folder / f"codes-{lang}.json", {"codes": part, "offers": links.get(lang, []), "people": people,
                                                    "about": {b: about[b] for b in sorted({r["brand"] for r in [*part, *links.get(lang, [])]}) if b in about}})
    index = {
        "updated_at": now.isoformat(timespec="seconds"),
        "total": len(rows),
        "offers": len(offer_rows),
        "brands": len({r["brand"] for r in rows}),
        "people": len({s["c"] for r in rows for s in r["sources"]}),
        "countries": dict(Counter(x for r in rows for x in r["countries"]).most_common()),
        "markets": {lang: m["countries"] for lang, m in cfg["markets"].items()},
    }
    write_json(folder / "index.json", index)
    return index
