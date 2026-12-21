"""Récupération des vidéos YouTube, sans clé API.

Tout passe par les flux RSS publics des chaînes : ils contiennent la description
complète des 15 dernières vidéos et restent accessibles depuis les serveurs GitHub
(contrairement aux pages vidéo, que YouTube y bloque). La recherche par mots-clés
ne sert donc qu'à découvrir des chaînes ; leurs vidéos sont ensuite lues en RSS.
"""
from __future__ import annotations

import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Iterable, Optional

UA = "Mozilla/5.0 (compatible; promo-codes-collector/2.0)"
WORKERS = 8
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
# Filtres de la page de résultats YouTube : tri par date, puis « ce mois-ci » par pertinence.
SEARCH_FILTERS = ("CAI%3D", "EgIIBA%3D%3D")


@dataclass
class Video:
    video_id: str
    title: str
    channel: str
    channel_id: str
    published: str  # ISO 8601
    description: str

    def to_dict(self) -> dict:
        return asdict(self)


def log(*a) -> None:
    print("[collecte]", *a, file=sys.stderr, flush=True)


def http_get(url: str, timeout: int = 15, retries: int = 2) -> str:
    """GET avec nouvelle tentative : les flux de YouTube échouent parfois au hasard."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == retries:
                raise
            time.sleep(1 + attempt)
    raise AssertionError("inaccessible")


# ---------------------------------------------------------------- chaînes

def resolve_channel_id(ref: str) -> Optional[str]:
    """Accepte 'UCxxxx', '@pseudo' ou une URL de chaîne."""
    ref = ref.strip()
    m = re.search(r"(?:^|/channel/)(UC[\w-]{22})$", ref)
    if m:
        return m.group(1)
    url = ref if ref.startswith("http") else "https://www.youtube.com/@" + ref.lstrip("@")
    try:
        html = http_get(url)
    except Exception as e:
        log(f"chaîne introuvable {ref} : {e}")
        return None
    for pat in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"externalId":"(UC[\w-]{22})"'):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    log(f"identifiant non trouvé pour {ref}")
    return None


def fetch_channel_rss(channel_id: str) -> list[Video]:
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
    """Lit plusieurs chaînes en parallèle ; une chaîne en panne n'arrête pas les autres."""
    ids = list(dict.fromkeys(channel_ids))

    def one(cid: str):
        try:
            return fetch_channel_rss(cid)
        except Exception as e:
            return f"{cid} : {e}"

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(one, ids))
    errors = [r for r in results if isinstance(r, str)]
    if errors:
        log(f"{len(errors)} chaîne(s) illisible(s) sur {len(ids)}, ex. {errors[0]}")
    return [v for r in results if not isinstance(r, str) for v in r]


# ---------------------------------------------------------------- découverte par recherche

def search_channels(queries: Iterable[str], per_query: int) -> list[str]:
    """Identifiants des chaînes dont une vidéo récente répond aux recherches."""
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": per_query}

    def one(job: tuple[str, str]) -> list[str]:
        q, sp = job
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": q}) + "&sp=" + sp
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                entries = (ydl.extract_info(url, download=False) or {}).get("entries") or []
            return [e["channel_id"] for e in entries if e and e.get("channel_id")]
        except Exception as e:
            log(f"recherche {q} échouée : {e}")
            return []

    jobs = [(q, sp) for q in queries for sp in SEARCH_FILTERS]
    with ThreadPoolExecutor(4) as pool:
        found = [cid for ids in pool.map(one, jobs) for cid in ids]
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- liens raccourcis

_resolve_cache: dict[str, str] = {}


def resolve_url(url: str) -> str:
    """Suit les redirections d'un lien raccourci (bit.ly...) pour trouver la vraie marque."""
    if url not in _resolve_cache:
        final = url
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=6) as r:
                final = r.geturl()
        except urllib.error.HTTPError as e:
            final = e.geturl() or url  # le site refuse les robots, mais on connaît son adresse
        except Exception:
            pass
        _resolve_cache[url] = final
    return _resolve_cache[url]
