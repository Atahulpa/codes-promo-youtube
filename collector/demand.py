"""Ce que les visiteurs ont cherché sur le site -> marques et youtubeurs à aller chercher sur YouTube.

Les recherches brutes restent dans la base privée du petit serveur (dossier serveur/).
Seuls les mots reconnus comme une vraie marque ou un vrai youtubeur sont écrits dans data/demandes.json.

What visitors searched for on the site -> brands and YouTubers to look for on YouTube.

Raw searches stay in the private database of the small server (serveur/ folder). Only words recognised as a
real brand or a real YouTuber are written in data/demandes.json.
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import fetch
from .fetch import find_channel, log, search_channels

# Words looked for per run, most requested first. With the key: two official searches per word, out of 100
# per day.
MAX_TERMS = 60
MAX_TERMS_API = 12  # deux recherches officielles par mot, sur 100 par jour


def plain(s: str) -> str:
    """"L'Oréal" -> "loreal", to compare names."""
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)


def fetch_demand(url: str, token: str) -> dict:
    """{"recherches": [{"terme", "pays", "fois", "sans_resultat"}], "copies": {id: n}, "votes": {id: [oui, non]}} ; vide si le serveur ne répond pas.

    {"recherches": [{"terme", "pays", "fois", "sans_resultat"}], "copies": {id: n}, "votes": {id: [yes,
    no]}}; empty if the server does not answer.
    """
    empty = {"recherches": [], "copies": {}, "votes": {}}
    if not url or not token:
        return empty
    req = urllib.request.Request(url.rstrip("/") + "/resume", headers={"Authorization": f"Bearer {token}", "User-Agent": "codes-promo-collector"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return {**empty, **json.loads(r.read())}
    except Exception as e:
        log(f"recherches des visiteurs illisibles : {e}")
        return empty


def look_up(searches: list[dict], cfg: dict, blocked) -> tuple[dict[str, dict], list[str]]:
    """Cherche chaque mot sur YouTube. Renvoie ({channel_id: fiche demandée}, [chaînes qui parlent de la marque]).

    Look for each word on YouTube. Returns ({channel_id: requested record}, [channels that talk about the
    brand]).
    """
    lang_of = {c: lang for lang, m in cfg["markets"].items() for c in m["countries"]}
    terms: dict[str, dict] = {}
    # Group the spellings of the same word ("Nike", "nike") and skip the excluded topics.
    for s in searches:
        key = plain(s["terme"])
        if len(key) >= 2 and not (blocked and blocked.search(s["terme"])):
            t = terms.setdefault(key, {"terme": s["terme"], "pays": s["pays"], "fois": 0})
            t["fois"] += s["fois"]
    top = sorted(terms.values(), key=lambda t: -t["fois"])[:MAX_TERMS_API if fetch.API else MAX_TERMS]
    where = [(t, t["pays"] if t["pays"] in lang_of else "FR") for t in top]
    with ThreadPoolExecutor(6) as pool:
        people = list(pool.map(lambda w: find_channel(w[0]["terme"], w[1], lang_of.get(w[1], "fr")), where))
    asked = {p["id"]: {"name": p["name"], "subs": p["subs"], "asked": t["fois"]}
             for p, (t, _) in zip(people, where) if p and p["subs"] >= cfg["follow"]["min_subscribers_shown"]}
    jobs = [(f'{t["terme"]} {cfg["markets"][lang_of.get(c, "fr")]["word"]}', c, lang_of.get(c, "fr")) for t, c in where]
    return asked, search_channels(jobs, 15, filters=("EgIIBA%3D%3D",)) if jobs else []


def confirmed(searches: list[dict], codes: list[dict], channels: dict[str, dict], old: dict) -> dict:
    """La base publique des demandes : seulement ce qui correspond à une marque ou à une chaîne connue.

    The public list of requests: only what matches a known brand or channel.
    The highest number ever seen is kept.
    """
    brands = {plain(c["brand"]): c["brand"] for c in codes}
    counts = {plain(b): 0 for b in brands.values()}
    for c in codes:
        counts[plain(c["brand"])] += 1
    people = {plain(c["name"]): c["name"] for c in channels.values() if c.get("name") and (c.get("asked") or c.get("codes"))}
    base = {"marques": dict(old.get("marques", {})), "youtubeurs": dict(old.get("youtubeurs", {}))}
    fresh: dict[tuple[str, str], int] = {}
    for s in searches:
        key = plain(s["terme"])
        for kind, known in (("marques", brands), ("youtubeurs", people)):
            if key in known:
                fresh[kind, known[key]] = fresh.get((kind, known[key]), 0) + s["fois"]
    for (kind, name), n in fresh.items():
        base[kind][name] = {"recherches": max(n, base[kind].get(name, {}).get("recherches", 0))}
    for name, info in base["marques"].items():
        info["codes"] = counts.get(plain(name), 0)
    for kind in base:
        base[kind] = dict(sorted(base[kind].items(), key=lambda kv: (-kv[1]["recherches"], kv[0].lower())))
    return base
