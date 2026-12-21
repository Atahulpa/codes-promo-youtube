"""Récupération des vidéos YouTube, sans clé API payante.

- Chaînes suivies : flux RSS public de YouTube (description complète incluse).
- Recherche par mots-clés : yt-dlp (logiciel libre).
- Plan B facultatif : clé GRATUITE YouTube Data API v3 dans la variable
  d'environnement YOUTUBE_API_KEY (quota gratuit, jamais facturé).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from typing import Iterable, Optional

UA = "Mozilla/5.0 (compatible; promo-codes-collector/1.0)"
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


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


def log(*a):
    print("[fetch]", *a, file=sys.stderr)


def http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- chaînes (RSS)

def resolve_channel_id(ref: str) -> Optional[str]:
    """Accepte 'UCxxxx', '@handle' ou une URL de chaîne."""
    ref = ref.strip()
    if re.fullmatch(r"UC[\w-]{22}", ref):
        return ref
    m = re.search(r"/channel/(UC[\w-]{22})", ref)
    if m:
        return m.group(1)
    url = ref if ref.startswith("http") else f"https://www.youtube.com/{ref if ref.startswith('@') else '@' + ref}"
    try:
        html = http_get(url)
    except Exception as e:
        log(f"chaîne introuvable {ref}: {e}")
        return None
    for pat in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"externalId":"(UC[\w-]{22})"', r'"channelId":"(UC[\w-]{22})"'):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    log(f"ID de chaîne non trouvé pour {ref}")
    return None


def fetch_channel_rss(channel_id: str) -> list[Video]:
    xml = http_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("atom:entry", NS):
        out.append(Video(
            video_id=e.findtext("yt:videoId", "", NS),
            title=e.findtext("atom:title", "", NS),
            channel=e.findtext("atom:author/atom:name", "", NS),
            channel_id=e.findtext("yt:channelId", channel_id, NS),
            published=e.findtext("atom:published", "", NS),
            description=e.findtext("media:group/media:description", "", NS) or "",
        ))
    return out


# ---------------------------------------------------------------- recherche (yt-dlp)

def _iso_from_ytdlp(info: dict) -> str:
    ts = info.get("timestamp") or info.get("release_timestamp")
    if ts:
        return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(ts))
    d = info.get("upload_date")  # YYYYMMDD
    if d and len(d) == 8:
        return f"{d[:4]}-{d[4:6]}-{d[6:]}T00:00:00+00:00"
    return ""


def search_ytdlp(queries: Iterable[str], per_query: int, skip_ids: set[str], max_new: int) -> list[Video]:
    try:
        import yt_dlp
    except ImportError:
        log("yt-dlp non installé, recherche ignorée")
        return []
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "ignoreerrors": True}
    ids: list[str] = []
    with yt_dlp.YoutubeDL({**base, "extract_flat": True, "playlistend": per_query}) as ydl:
        for q in queries:
            try:
                # Page de recherche triée par date de mise en ligne (sp=CAI%3D).
                url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": q}) + "&sp=CAI%253D"
                res = ydl.extract_info(url, download=False) or {}
            except Exception as e:
                log(f"recherche '{q}' échouée: {e}")
                continue
            n = 0
            for ent in res.get("entries") or []:
                vid = (ent or {}).get("id")
                if vid and vid not in skip_ids and vid not in ids:
                    ids.append(vid)
                    n += 1
            log(f"recherche '{q}': {n} nouvelles vidéos")
    ids = ids[:max_new]
    out: list[Video] = []
    with yt_dlp.YoutubeDL(base) as ydl:
        for vid in ids:
            try:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
            except Exception as e:
                log(f"vidéo {vid} échouée: {e}")
                continue
            if not info:
                continue
            out.append(Video(
                video_id=vid,
                title=info.get("title", ""),
                channel=info.get("channel") or info.get("uploader") or "",
                channel_id=info.get("channel_id", ""),
                published=_iso_from_ytdlp(info),
                description=info.get("description") or "",
            ))
    return out


# ---------------------------------------------------------------- plan B : API gratuite

def search_api(queries: Iterable[str], per_query: int, skip_ids: set[str], max_new: int, key: str) -> list[Video]:
    ids: list[str] = []
    for q in queries:
        params = urllib.parse.urlencode({
            "part": "id", "type": "video", "order": "date", "maxResults": min(per_query, 50),
            "q": q, "key": key, "relevanceLanguage": "fr",
        })
        try:
            data = json.loads(http_get(f"https://www.googleapis.com/youtube/v3/search?{params}"))
        except Exception as e:
            log(f"API recherche '{q}' échouée: {e}")
            continue
        for it in data.get("items", []):
            vid = it.get("id", {}).get("videoId")
            if vid and vid not in skip_ids and vid not in ids:
                ids.append(vid)
    ids = ids[:max_new]
    out: list[Video] = []
    for i in range(0, len(ids), 50):
        params = urllib.parse.urlencode({"part": "snippet", "id": ",".join(ids[i:i + 50]), "key": key})
        try:
            data = json.loads(http_get(f"https://www.googleapis.com/youtube/v3/videos?{params}"))
        except Exception as e:
            log(f"API vidéos échouée: {e}")
            continue
        for it in data.get("items", []):
            s = it["snippet"]
            out.append(Video(it["id"], s.get("title", ""), s.get("channelTitle", ""), s.get("channelId", ""),
                             s.get("publishedAt", ""), s.get("description", "")))
    return out


def search_videos(queries: list[str], per_query: int, skip_ids: set[str], max_new: int) -> list[Video]:
    vids = search_ytdlp(queries, per_query, skip_ids, max_new)
    key = os.environ.get("YOUTUBE_API_KEY")
    if not vids and key:
        log("yt-dlp n'a rien donné → plan B API gratuite")
        vids = search_api(queries, per_query, skip_ids, max_new, key)
    return vids


# ---------------------------------------------------------------- liens raccourcis

_resolve_cache: dict[str, str] = {}


def resolve_url(url: str) -> str:
    """Suit les redirections d'un lien raccourci (bit.ly...) pour trouver la vraie marque."""
    if url in _resolve_cache:
        return _resolve_cache[url]
    final = url
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8) as r:
            final = r.geturl()
    except Exception:
        pass
    _resolve_cache[url] = final
    return final
