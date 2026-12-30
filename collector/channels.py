"""Ce qu'on sait des chaînes : abonnés, pays, et lesquelles relire chaque jour.

What is known about the channels: subscribers, country, and which ones to read again every day.
"""
from __future__ import annotations

from collections import Counter, defaultdict

# Country name on the YouTube page -> two-letter code. When adding a market to config.json, add its
# countries here.
COUNTRY_CODES = {
    "France": "FR", "Belgium": "BE", "Switzerland": "CH", "Canada": "CA", "United States": "US", "United Kingdom": "GB",
    "Australia": "AU", "Ireland": "IE", "Germany": "DE", "Austria": "AT", "Spain": "ES", "Mexico": "MX", "Argentina": "AR",
    "Colombia": "CO", "Chile": "CL", "Italy": "IT", "Brazil": "BR", "Portugal": "PT", "Netherlands": "NL", "Poland": "PL",
}


def country_of(lang: str, info: dict, markets: dict) -> str:
    """Pays où ranger un code : celui de la chaîne s'il parle la langue de la vidéo, sinon celui de la langue.

    Un youtubeur français installé à Dubaï reste donc rangé en France.

    Country under which a code is filed: that of the channel if people speak the language of the video
    there, otherwise that of the language.

    A French YouTuber living in Dubai therefore stays in France.
    """
    country = info.get("country") or ""  # « France » (page YouTube) ou « FR » (API)
    code = COUNTRY_CODES.get(country) or (country if country in COUNTRY_CODES.values() else None)
    market = markets.get(lang)
    if market:
        return code if code in market["countries"] else market["country"]
    if code and any(code in m["countries"] for m in markets.values()):
        return code
    return markets["en"]["country"] if "en" in markets else next(iter(markets.values()))["country"]


def update_channels(channels: dict[str, dict], codes: list[dict], offers: list[dict] = ()) -> None:
    """Met à jour nom, langue, nombre de codes et date du dernier code de chaque chaîne.

    Update the name, language, number of codes and date of the last code of each channel. `channels` is
    changed in place.
    """
    seen: dict[str, dict] = defaultdict(lambda: {"codes": 0, "last_code": "", "langs": defaultdict(int)})
    for c in codes:
        # One channel counts once per code, even when several of its videos quote it (the most recent one is
        # kept).
        for s in {s.get("channel_id"): s for s in reversed(c["sources"])}.values():
            if not s.get("channel_id"):
                continue
            e = seen[s["channel_id"]]
            e["codes"] += 1
            e["langs"][s.get("lang") or c["lang"]] += 1
            if s["published"] >= e["last_code"]:
                e["last_code"], e["name"] = s["published"], s["channel"]
    for cid, info in channels.items():
        if cid not in seen:
            info["codes"] = 0
    for cid, e in seen.items():
        langs = e.pop("langs")
        channels.setdefault(cid, {}).update(e, lang=max(langs, key=langs.get))
    count = Counter(o["sources"][0]["channel_id"] for o in offers)
    for o in reversed(offers):
        s = o["sources"][0]
        channels.setdefault(s["channel_id"], {}).update(name=s["channel"])
        channels[s["channel_id"]].setdefault("lang", o["lang"])
    for cid, info in channels.items():
        info.pop("offers", None)
        if count[cid]:
            info["offers"] = count[cid]


def to_follow(channels: dict[str, dict], rule: dict) -> list[str]:
    """Chaînes à relire chaque jour : beaucoup d'abonnés OU beaucoup de codes, les plus utiles d'abord.

    Channels to read every day: many subscribers OR many codes, the most useful first.
    `rule` is the "follow" block of config.json.
    """
    def useful(c: dict) -> bool:
        """Unknown number of subscribers: the channel gets the benefit of the doubt."""
        if c.get("asked"):
            return True  # demandée par des visiteurs du site
        if not c.get("codes") and not c.get("offers"):
            return False
        return c.get("subs") is None or c["subs"] >= rule["min_subscribers"] or \
            (c.get("codes", 0) >= rule["min_codes"] and c["subs"] >= rule["min_subscribers_shown"])

    keep = [(cid, c) for cid, c in channels.items() if useful(c)]
    # Order: asked by visitors, then number of codes + 1 point per 100,000 subscribers.
    keep.sort(key=lambda kv: (bool(kv[1].get("asked")), kv[1].get("codes", 0) + (kv[1].get("subs") or 0) / 1e5, kv[0]), reverse=True)
    return [cid for cid, _ in keep[: rule["max_channels"]]]


def to_look_up(channels: dict[str, dict], today: str, limit: int) -> list[str]:
    """Chaînes dont on ne connaît pas encore les abonnés, puis les fiches les plus anciennes.

    Channels whose subscribers are not known yet, then the oldest records (checked before this month).
    """
    todo = [(cid, c) for cid, c in channels.items() if c.get("codes") or c.get("offers") or c.get("asked")]
    new = sorted((kv for kv in todo if "checked" not in kv[1]), key=lambda kv: -kv[1].get("codes", 0))
    old = sorted((kv for kv in todo if "checked" in kv[1] and kv[1]["checked"][:7] < today[:7]), key=lambda kv: kv[1]["checked"])
    return [cid for cid, _ in [*new, *old[: limit // 4]][:limit]]
