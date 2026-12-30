"""Récupération des vidéos YouTube. Marche sans clé ; avec la clé gratuite, voir official.py.

Tout passe par les flux RSS publics des chaînes : ils contiennent la description
complète des 15 dernières vidéos et restent accessibles depuis les serveurs GitHub
(contrairement aux pages vidéo, que YouTube y bloque). La recherche par mots-clés
ne sert donc qu'à découvrir des chaînes ; leurs vidéos sont ensuite lues en RSS.

Reads YouTube videos. Works without a key; with the free key, see official.py.

Everything goes through the public RSS feeds of the channels: they contain the full description of the last
15 videos and can be read from GitHub's servers (unlike video pages, which YouTube blocks there). Keyword
search is therefore only used to discover channels; their videos are then read through RSS.
"""
from __future__ import annotations

import gzip
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Iterable, Optional

from .official import Api

UA = "Mozilla/5.0 (compatible; promo-codes-collector/2.0)"
# Requests at the same time. More would get the collector blocked.
WORKERS = 8
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
# Filtres de la page de résultats YouTube : tri par date, « ce mois-ci » par pertinence,
# et « ce mois-ci » par nombre de vues (les gros youtubeurs).
# Filters of the YouTube results page: by date, "this month" by relevance, and "this month" by number of
# views (the big YouTubers). ORDERS gives the same sorting for the API.
SEARCH_FILTERS = ("CAI%3D", "EgIIBA%3D%3D", "CAMSBAgEEAE%3D")
CHANNEL_FILTER = "EgIQAg%3D%3D"  # seulement des chaînes
ORDERS = dict(zip(SEARCH_FILTERS, ("date", "relevance", "viewCount")))  # les mêmes tris, pour l'API

API: Optional[Api] = None  # rempli par use_key()


def use_key(key: str) -> Optional[Api]:
    """Turn the official API on, or off when the key is empty."""
    global API
    API = Api(key.strip(), log) if key and key.strip() else None
    return API


@dataclass
class Video:
    """A video as it is used everywhere in the collector."""
    video_id: str
    title: str
    channel: str
    channel_id: str
    published: str  # ISO 8601
    description: str

    def to_dict(self) -> dict:
        return asdict(self)


def log(*a) -> None:
    """Message in the log. It goes to the error output so as not to mix with results."""
    print("[collecte]", *a, file=sys.stderr, flush=True)


class Blocked(Exception):
    """YouTube demande une vérification « pas un robot » : on s'arrête, on ne la contourne pas.

    YouTube asks for a "not a robot" check: we stop, we do not get around it.
    """


def http_get(url: str, timeout: int = 15, retries: int = 2) -> str:
    """GET avec nouvelle tentative : les flux de YouTube échouent parfois au hasard.

    GET with retries: YouTube feeds sometimes fail at random.
    """
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if "/sorry/" in r.geturl():
                    raise Blocked(url)
                raw = r.read()
            return (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if isinstance(e, urllib.error.HTTPError) and (e.code == 429 or "/sorry/" in (e.geturl() or "")):
                raise Blocked(url) from e
            if attempt == retries:
                raise
            time.sleep(1 + attempt)
    raise AssertionError("inaccessible")


# ---------------------------------------------------------------- chaînes

def resolve_channel_id(ref: str) -> Optional[str]:
    """Accepte 'UCxxxx', '@pseudo', une URL de chaîne, ou simplement le nom (« Nota Bene »).

    Accepts 'UCxxxx', '@handle', the address of a channel, or simply its name ("Nota Bene").
    """
    ref = ref.strip()
    if not ref.startswith(("UC", "@", "http")):
        found = find_channel(ref)
        return found["id"] if found and found["subs"] >= 20000 else None  # évite les homonymes minuscules
    m = re.search(r"(?:^|/channel/)(UC[\w-]{22})$", ref)
    if m:
        return m.group(1)
    if API:
        handle = re.search(r"@[^/?\s]+", ref)
        return API.by_handle(handle.group(0)) if handle else None
    url = ref if ref.startswith("http") else "https://www.youtube.com/@" + ref.lstrip("@")
    try:
        html = http_get(url)
    except Exception as e:
        log(f"chaîne introuvable {ref} : {e}")
        return None
    # Two places where the page gives the id; YouTube changes its pages from time to time.
    for pat in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"externalId":"(UC[\w-]{22})"'):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    log(f"identifiant non trouvé pour {ref}")
    return None


def fetch_channel_rss(channel_id: str) -> list[Video]:
    """The last 15 videos of a channel."""
    root = ET.fromstring(http_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"))
    return [
        Video(
            video_id=e.findtext("yt:videoId", "", NS),
            title=e.findtext("atom:title", "", NS),
            channel=e.findtext("atom:author/atom:name", "", NS),
            channel_id=channel_id,
            published=e.findtext("atom:published", "", NS),
            description=e.findtext("media:group/media:description", "", NS) or "",
        )
        for e in root.findall("atom:entry", NS)
    ]


def fetch_channels(channel_ids: Iterable[str]) -> list[Video]:
    """Lit plusieurs chaînes en parallèle ; une chaîne en panne n'arrête pas les autres.

    Read several channels at the same time; one that fails does not stop the others.
    """
    ids = list(dict.fromkeys(channel_ids))
    blocked = False

    def one(cid: str):
        # As soon as one channel is refused, the others are no longer requested.
        nonlocal blocked
        if blocked:
            return f"{cid} : non lue, YouTube demande de ralentir"
        try:
            return fetch_channel_rss(cid)
        except Blocked:
            blocked = True
            return f"{cid} : YouTube demande de ralentir"
        except Exception as e:
            return f"{cid} : {e}"

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(one, ids))
    errors = [r for r in results if isinstance(r, str)]
    if errors:
        log(f"{len(errors)} chaîne(s) illisible(s) sur {len(ids)}, ex. {errors[0]}")
    return [v for r in results if not isinstance(r, str) for v in r]


# ---------------------------------------------------------------- découverte par recherche

def _search(query: str, sp: str, limit: int, country: str, lang: str) -> list[dict]:
    """Une page de résultats YouTube, vue depuis un pays donné.

    One page of YouTube results, seen from a given country.
    """
    import yt_dlp

    params = urllib.parse.urlencode({"search_query": query, "gl": country, "hl": lang, "persist_gl": 1, "persist_hl": 1})
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": limit}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/results?{params}&sp={sp}", download=False)
        return [e for e in (info or {}).get("entries") or [] if e and e.get("channel_id")]
    except Exception as e:
        log(f"recherche {query} échouée : {e}")
        return []


def search_channels(jobs: Iterable[tuple[str, str, str]], per_query: int, filters=SEARCH_FILTERS) -> list[str]:
    """jobs = [(recherche, pays, langue)]. Identifiants des chaînes dont une vidéo récente répond.

    jobs = [(search, country, language)]. Ids of the channels that have a recent matching video.
    """
    if API:
        after = (date.today() - timedelta(days=30)).isoformat()
        with ThreadPoolExecutor(6) as pool:
            found = pool.map(lambda j: API.search(j[0], j[1], j[2], ORDERS.get(j[3], "relevance"), after),
                             [(*job, sp) for job in jobs for sp in filters])
            return list(dict.fromkeys(cid for ids in found for cid in ids))
    todo = [(q, sp, per_query, country, lang) for q, country, lang in jobs for sp in filters]
    with ThreadPoolExecutor(WORKERS) as pool:
        found = [e["channel_id"] for entries in pool.map(lambda j: _search(*j), todo) for e in entries]
    return list(dict.fromkeys(found))


def find_channel(name: str, country: str = "FR", lang: str = "fr") -> Optional[dict]:
    """La chaîne qui porte ce nom (la plus suivie en cas d'homonymes), ou None.

    The channel with this name (the most followed if there are several), or None.
    """
    def plain(s: str) -> str:
        s = unicodedata.normalize("NFKD", (s or "").lower())
        return re.sub(r"[^a-z0-9]", "", s)

    if API:
        found = API.channels(API.search(name, country, lang, kind="channel"))
        same = [{"id": cid, "name": c["name"], "subs": c.get("subs", 0)} for cid, c in found.items()
                if plain(name) and plain(name) in (plain(c["name"]), plain(c["handle"]))]
        return max(same, key=lambda c: c["subs"], default=None)
    same = [e for e in _search(name, CHANNEL_FILTER, 10, country, lang)
            if plain(name) and plain(name) in (plain(e.get("channel") or e.get("title")), plain(e.get("uploader_id")))]
    best = max(same, key=lambda e: e.get("channel_follower_count") or 0, default=None)
    return best and {"id": best["channel_id"], "name": best.get("channel") or best.get("title"),
                     "subs": best.get("channel_follower_count") or 0}


# ---------------------------------------------------------------- abonnés et pays d'une chaîne

def parse_count(text: str) -> int:
    """« 2.61M subscribers » -> 2610000.

    "2.61M subscribers" -> 2610000.
    """
    m = re.match(r"([\d.,]+)\s*([KMB]?)", text)
    return round(float(m.group(1).replace(",", "")) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m.group(2)]) if m else 0


def channel_info(channel_id: str) -> Optional[dict]:
    """{"subs": 392000, "country": "France", "avatar": "https://yt3..."} d'après la page « À propos ». None si illisible.

    {"subs": 392000, "country": "France", "avatar": "https://yt3..."} from the "About" page. None if
    unreadable.
    """
    try:
        html = http_get(f"https://www.youtube.com/channel/{channel_id}/about?hl=en&gl=US", retries=1)
    except Blocked:
        raise
    except Exception:
        return None
    subs = re.search(r'"subscriberCountText":"([^"]+)"', html)
    country = re.search(r'"country":"([^"]+)"', html)
    avatar = re.search(r'<meta property="og:image" content="(https://yt3\.[^"=]+)', html)
    if not subs:
        return None
    return {"subs": parse_count(subs.group(1)), "country": country.group(1) if country else None,
            "avatar": avatar.group(1) if avatar else None}


def channel_infos(channel_ids: Iterable[str], seconds: float = 600) -> dict[str, dict]:
    """Fiches des chaînes. S'arrête au bout de `seconds` : YouTube ralentit parfois, le reste attendra demain.

    Records of the channels. Stops after `seconds`: YouTube sometimes slows down, the rest will wait until
    tomorrow.
    """
    ids = list(dict.fromkeys(channel_ids))
    if API:
        return {cid: {k: v for k, v in c.items() if k in ("subs", "country", "avatar")} for cid, c in API.channels(ids).items()}
    end = time.monotonic() + seconds
    blocked = False

    def one(cid: str) -> Optional[dict]:
        nonlocal blocked
        if blocked or time.monotonic() > end:
            return None
        try:
            return channel_info(cid)
        except Blocked:
            blocked = True
            log("YouTube demande de ralentir : les fiches restantes attendront demain")
            return None

    with ThreadPoolExecutor(WORKERS) as pool:
        infos = pool.map(one, ids)
        return {cid: info for cid, info in zip(ids, infos) if info}


# ---------------------------------------------------------------- liens raccourcis

_resolve_cache: dict[str, str] = {}


def resolve_url(url: str) -> str:
    """Suit les redirections d'un lien raccourci (bit.ly...) pour trouver la vraie marque.

    Follow the redirections of a short link (bit.ly...) to find the real brand.
    """
    if url not in _resolve_cache:
        final = url
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=6) as r:
                final = r.geturl()
        except urllib.error.HTTPError as e:
            # The site refuses robots, but its address is now known.
            final = e.geturl() or url  # le site refuse les robots, mais on connaît son adresse
        except Exception:
            pass
        _resolve_cache[url] = final
    return _resolve_cache[url]
