"""L'API officielle de YouTube (gratuite, facultative) : active seulement si le secret YOUTUBE_KEY existe.

Quota gratuit par jour : 10 000 unités (1 unité = une page de 50 vidéos ou de 50 chaînes) et 100 recherches.
On reste volontairement en dessous. Le règlement de l'API interdit de lire en même temps les pages de YouTube comme
un robot, et de garder des données plus de 30 jours sans les vérifier : avec la clé, la recherche et les fiches de
chaînes passent donc par ici, et toutes les vidéos citées sont revérifiées à chaque collecte.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, Optional

ROOT = "https://www.googleapis.com/youtube/v3/"
MAX_UNITS = 9000
MAX_SEARCHES = 95
MAX_PAGES = 6  # 300 vidéos par chaîne au plus


class Refused(Exception):
    """La clé ou le quota est refusé : inutile de continuer aujourd'hui."""


def _get(url: str, key: str) -> dict:
    # La clé voyage dans un en-tête, jamais dans l'adresse : elle ne peut donc pas finir dans un journal.
    req = urllib.request.Request(url, headers={"X-Goog-Api-Key": key, "User-Agent": "promo-codes-collector"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403, 429):
            found = re.search(r'"reason":\s*"(\w+)"', e.read().decode("utf-8", "replace"))
            raise Refused(f"{e.code} {found.group(1) if found else ''}".strip()) from None
        if e.code == 404:
            return {}  # chaîne ou liste supprimée
        raise


def _batches(ids: Iterable[str]) -> list[list[str]]:
    ids = list(dict.fromkeys(ids))
    return [ids[i:i + 50] for i in range(0, len(ids), 50)]


class Api:
    def __init__(self, key: str, log: Callable = print, get: Callable[[str, str], dict] = _get):
        self._key, self._get, self._log = key, get, log
        self.units = self.searches = 0
        self.stopped = False

    def _call(self, what: str, **params) -> Optional[dict]:
        """La réponse, ou None si la question est restée sans réponse (panne, quota)."""
        search = what == "search"
        if self.stopped or (self.searches >= MAX_SEARCHES if search else self.units >= MAX_UNITS):
            return None
        if search:
            self.searches += 1
        else:
            self.units += 1
        try:
            return self._get(ROOT + what + "?" + urllib.parse.urlencode(params), self._key)
        except Refused as e:
            if not self.stopped:
                self._log(f"API YouTube refusée ({e}) : la collecte continue avec les flux publics seulement")
            self.stopped = True
        except Exception as e:
            self._log(f"API YouTube, {what} : {type(e).__name__}")
        return None

    def _map(self, fn, items) -> list:
        with ThreadPoolExecutor(6) as pool:
            return list(pool.map(fn, items))

    # -------------------------------------------------------------- recherche
    def search(self, query: str, country: str, lang: str, order: str = "relevance", after: str = "", kind: str = "video") -> list[str]:
        """Identifiants des chaînes qui répondent."""
        extra = {"publishedAfter": after + "T00:00:00Z"} if after and kind == "video" else {}
        data = self._call("search", part="snippet", q=query, type=kind, maxResults=50 if kind == "video" else 10,
                          regionCode=country, relevanceLanguage=lang, order=order, **extra)
        return list(dict.fromkeys(i["snippet"]["channelId"] for i in (data or {}).get("items", [])))

    # -------------------------------------------------------------- chaînes
    def channels(self, ids: Iterable[str]) -> dict[str, dict]:
        """{id: {name, handle, subs, country, avatar}} ; « subs » absent si la chaîne le cache."""
        out = {}
        for data in self._map(lambda b: self._call("channels", part="snippet,statistics", id=",".join(b), maxResults=50), _batches(ids)):
            out.update(self._read_channels(data))
        return out

    def by_handle(self, handle: str) -> Optional[str]:
        return next(iter(self._read_channels(self._call("channels", part="snippet,statistics", forHandle=handle))), None)

    @staticmethod
    def _read_channels(data: Optional[dict]) -> dict[str, dict]:
        out = {}
        for c in (data or {}).get("items", []):
            s, n = c["snippet"], c.get("statistics", {})
            info = {"name": s["title"], "handle": s.get("customUrl", ""), "country": s.get("country"),
                    "avatar": s.get("thumbnails", {}).get("default", {}).get("url", "").split("=")[0].replace("yt3.ggpht.com", "yt3.googleusercontent.com") or None}
            if not n.get("hiddenSubscriberCount") and "subscriberCount" in n:
                info["subs"] = int(n["subscriberCount"])
            out[c["id"]] = info
        return out

    # -------------------------------------------------------------- vidéos
    def history(self, channel_id: str, since: str) -> Optional[list[dict]]:
        """Toutes les vidéos publiées depuis `since`, avec leur description. None si la lecture a été interrompue."""
        videos, page = [], ""
        for _ in range(MAX_PAGES):
            more = {"pageToken": page} if page else {}
            data = self._call("playlistItems", part="snippet,contentDetails", playlistId="UU" + channel_id[2:], maxResults=50, **more)
            if data is None:
                return None
            for i in data.get("items", []):
                published = i["contentDetails"].get("videoPublishedAt", "")  # vide : vidéo privée ou supprimée
                if published[:10] >= since:
                    videos.append({"video_id": i["contentDetails"]["videoId"], "title": i["snippet"]["title"], "channel": i["snippet"]["channelTitle"],
                                   "channel_id": channel_id, "published": published, "description": i["snippet"]["description"]})
            dates = [d for i in data.get("items", []) if (d := i["contentDetails"].get("videoPublishedAt", ""))]
            page = data.get("nextPageToken", "")
            if not page or (dates and min(dates)[:10] < since):
                break
        return videos

    def histories(self, channel_ids: list[str], since: str, budget: int) -> tuple[list[dict], list[str]]:
        """Lit le passé des chaînes dans l'ordre, dans la limite du budget. Renvoie (vidéos, chaînes entièrement lues)."""
        limit, videos, done = self.units + budget, [], []
        for i in range(0, len(channel_ids), 60):
            if self.stopped or self.units >= limit:
                break
            group = channel_ids[i:i + 60]
            for cid, found in zip(group, self._map(lambda c: self.history(c, since), group)):
                if found is not None:
                    videos += found
                    done.append(cid)
        return videos, done

    def texts(self, video_ids: Iterable[str]) -> dict[str, Optional[str]]:
        """{id: titre + description}, ou None pour une vidéo supprimée. Les vidéos non vérifiées sont absentes."""
        batches = _batches(video_ids)
        out: dict[str, Optional[str]] = {}
        for batch, data in zip(batches, self._map(lambda b: self._call("videos", part="snippet", id=",".join(b), maxResults=50), batches)):
            if data and "items" in data:
                out.update(dict.fromkeys(batch))
                out.update({v["id"]: v["snippet"]["title"] + "\n" + v["snippet"]["description"] for v in data["items"]})
        return out
