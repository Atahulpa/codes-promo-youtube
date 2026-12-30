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
ABOUT = Path(__file__).with_name("about.json")  # une phrase par marque, écrite à la main (about.en.json : en anglais)


def slug(name: str) -> str:
    """« L'Atelier Rose » -> « l-atelier-rose » (le site calcule la même chose).

    "L'Atelier Rose" -> "l-atelier-rose". The site computes the same thing (slug in app.js): change both
    together.
    """
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


# Conditions connues (« sur ta première commande »...) : le site les affiche dans la langue du visiteur, avec les
# phrases de site/langues/ (partie "when").
# Known conditions ("on your first order"...): the site shows them in the language of the visitor, with the
# sentences of site/langues/ (part "when"). To recognise another one, add a line here and in the 8 files.
_BEFORE = (r"(?:on|auf|en|sul|sulla|sull'|na|no|nas|em|op|bij|sur|all|the|your|you|deine|deinen|eure|die|tu|tuo|vuestr[oa]|sua|seu|je|jouw|uw|toda|la|"
           r"entire|any|ihre|ta|ton|votre|vos|tes|l'|toute|toutes)")
_FIRST = r"(?:first|1st|erste[nr]?|primer[ao]?|primeir[ao]|prim[oa]|eerste|pierwsze|premi[eè]re?|1\s?[eè]?re|1ʳᵉ|1er)"
_BUY = r"(?:orders?|purchase|bestellung|einkauf|pedido|compra|ordine|acquisto|bestelling|aankoop|zakupy|zam[óo]wienie|commandes?|achats?)"
CONDITIONS = [(re.compile(rf"(?i)^(?:{_BEFORE}\s*)*{p}[.! ]*$"), key) for p, key in (
    (rf"{_FIRST}\s+{_BUY}", "first_order"), (rf"{_FIRST}\s+box", "first_box"), (rf"(?:next|prochaine)\s+{_BUY}", "next_order"),
    (rf"{_FIRST}\s+(?:month|mois)", "first_month"), (rf"{_FIRST}\s+(?:year.*|ann[ée]e)", "first_year"), (_BUY, "order"),
    (r"(?:everything|sitewide|alles|todo|tutto|tudo|wszystko|ca[łl]y\s+asortyment|gesamte\s+sortiment|entire\s+site|der gesamten website|tout|boutique)", "sitewide"),
    (r"(?:web|tienda|tutto\s+il\s+sito|todo\s+el\s+sitio|site\s+todo|todo\s+o\s+site|tou[ts]\s+le\s+site|ensemble\s+du\s+site)", "sitewide"),
    (r"sous conditions, à lire sur le site", "terms"),
)]


def condition(detail: str) -> str | None:
    """« your first order », « en tu primer pedido » -> "first_order" ; None si la phrase n'est pas connue.

    "your first order", "en tu primer pedido" -> "first_order"; None when the sentence is not known (it is then shown
    as the YouTuber wrote it).
    """
    return next((key for pattern, key in CONDITIONS if pattern.match(detail)), None)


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
        if key := condition(row.get("detail") or ""):
            row["when"] = key
            del row["detail"]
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
    # Descriptions of the brands in other languages: collector/about.<language>.json. Without one, the site shows the category.
    others = {p.name.split(".")[1]: json.loads(p.read_text(encoding="utf-8")) for p in sorted(ABOUT.parent.glob("about.*.json"))}
    shown = {r["brand"] for r in [*rows, *offer_rows]}
    for lang, texts in others.items():
        write_json(folder / f"about-{lang}.json", {b: s for b, s in texts.items() if b in shown})
    index = {
        "updated_at": now.isoformat(timespec="seconds"),
        "total": len(rows),
        "offers": len(offer_rows),
        "brands": len({r["brand"] for r in rows}),
        "people": len({s["c"] for r in rows for s in r["sources"]}),
        "countries": dict(Counter(x for r in rows for x in r["countries"]).most_common()),
        "about": list(others),
        "markets": {lang: m["countries"] for lang, m in cfg["markets"].items()},
    }
    write_json(folder / "index.json", index)
    return index
