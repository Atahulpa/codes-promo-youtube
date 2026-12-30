"""Collecte complète : python -m collector [--no-search | --full-search] [--rescan] [--export-only]

Full collection: python -m collector [--no-search | --full-search] [--rescan] [--export-only]

This is the file to read first: main() runs all the steps in order. Settings are in config.json.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .channels import to_follow, to_look_up, update_channels
from .demand import confirmed, fetch_demand, look_up
from .export import export
from .extract import BrandBook, detect_lang, extract_codes, extract_offers
from .fetch import (SEARCH_FILTERS, WORKERS, Video, channel_infos, fetch_channels, log, resolve_channel_id,
                    resolve_url, search_channels, use_key)
from .merge import merge, merge_offers, refresh, verify

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).with_name("config.json")
SITE_DATA = ROOT / "site" / "data"
# Files of the database. codes.json is the full version; the site gets a lighter one.
# channel_ids: @handle of the config -> id. channels: subscribers, country. offers: discounts through a
# plain link. demandes: brands and YouTubers searched for by visitors. history: channels whose last 6 months
# have already been read by the API.
CODES = ROOT / "data" / "codes.json"                  # la base complète (le site en reçoit une version allégée)
SEEN = ROOT / "data" / "seen_videos.json"
CHANNEL_IDS = ROOT / "data" / "channel_ids.json"      # @pseudo de la config -> identifiant
CHANNELS = ROOT / "data" / "channels.json"            # chaînes qui donnent des codes : abonnés, pays...
OFFERS = ROOT / "data" / "offers.json"                # réductions par simple lien, sans code
DEMANDS = ROOT / "data" / "demandes.json"             # marques et youtubeurs cherchés par les visiteurs
HISTORY = ROOT / "data" / "history.json"              # chaînes dont l'API a déjà lu les 6 derniers mois
# MAX_SEEN: videos remembered so as not to read them again (the oldest are forgotten).
# HISTORY_UNITS: part of the free daily quota kept for old videos. SEARCHES_PER_DAY: official searches per
# day, out of 100.
MAX_SEEN = 120000
HISTORY_UNITS = 1500                                  # part du quota gratuit réservée chaque jour aux anciennes vidéos
SEARCHES_PER_DAY = 65                                 # recherches officielles par jour, sur 100


def load(path: Path, default):
    """Fichier absent -> valeur par défaut. Fichier abîmé -> erreur, pour ne jamais écraser la base.

    Missing file -> default value. Damaged file -> error, so that the database is never overwritten.
    """
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path: Path, data) -> None:
    """Write JSON into a temporary file and then rename it: an interruption never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def save_codes(codes: list[dict]) -> None:
    """Un code par ligne : les différences restent lisibles dans git.

    One code per line: differences stay readable in git.
    """
    CODES.parent.mkdir(parents=True, exist_ok=True)
    rows = ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in codes)
    head = json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(codes)})
    tmp = CODES.with_suffix(".tmp")
    tmp.write_text(f'{head[:-1]}, "codes": [\n{rows}\n]}}\n', encoding="utf-8")
    tmp.replace(CODES)


def blocked_pattern(words: list[str]) -> re.Pattern | None:
    """Regular expression of the excluded topics (blocked_keywords in config.json), or None."""
    return re.compile(r"(?i)(?<!\w)(?:" + "|".join(words) + r")(?!\w)") if words else None


def extract_all(videos: list[Video], cfg: dict, blocked: re.Pattern | None) -> list[tuple[dict, dict]]:
    """Codes of all these videos, as (code, video) pairs. Several videos are read at the same time."""
    def one(v: Video):
        try:
            promos = extract_codes(v.description, channel=v.channel, title=v.title, resolve_url=resolve_url,
                                   min_score=cfg.get("min_score", 6), blocked=blocked, published=v.published)
        # A strange description must not break the whole collection.
        except Exception as e:  # une description bizarre ne doit pas casser toute la collecte
            log(f"extraction échouée pour {v.video_id} : {e!r}")
            return []
        video = {**v.to_dict(), "lang": detect_lang(v.title + " " + v.description)}
        return [(p.to_dict(), video) for p in promos]

    with ThreadPoolExecutor(3 * WORKERS) as pool:  # surtout de l'attente (liens raccourcis à suivre)
        return [pair for pairs in pool.map(one, videos) for pair in pairs]


def extract_links(videos: list[Video], cfg: dict, blocked: re.Pattern | None, resolve=resolve_url) -> list[tuple[dict, dict]]:
    """Offres sans code, pour les vidéos qui en ont.

    Offers without a code, for the videos that have some.
    """
    def one(v: Video):
        try:
            codes = extract_codes(v.description, channel=v.channel, title=v.title, min_score=cfg.get("min_score", 6), blocked=blocked)
            offers = extract_offers(v.description, codes=codes, title=v.title, resolve_url=resolve, blocked=blocked, published=v.published,
                                    channel=v.channel)
        except Exception as e:
            log(f"offres illisibles pour {v.video_id} : {e!r}")
            return []
        video = {**v.to_dict(), "lang": detect_lang(v.title + " " + v.description)} if offers else {}
        return [(o, video) for o in offers]

    with ThreadPoolExecutor(3 * WORKERS) as pool:
        return [pair for pairs in pool.map(one, videos) for pair in pairs]


def save_channels(channels: dict[str, dict]) -> None:
    """Only keep the channels that give something or that a visitor asked for, sorted so that git shows small
    differences.
    """
    save(CHANNELS, {cid: c for cid, c in sorted(channels.items()) if c.get("codes") or c.get("offers") or c.get("asked")})


def main() -> int:
    """Return 0 when all went well, 1 when YouTube could not be reached (the database is then left untouched).
    """
    ap = argparse.ArgumentParser(prog="python -m collector")
    ap.add_argument("--no-search", action="store_true", help="lire seulement les chaînes déjà connues")
    ap.add_argument("--full-search", action="store_true", help="lancer toutes les recherches (sinon un tiers par jour)")
    ap.add_argument("--rescan", action="store_true", help="réanalyser aussi les vidéos déjà vues")
    ap.add_argument("--export-only", action="store_true", help="refaire seulement les fichiers du site")
    args = ap.parse_args()

    cfg = load(CONFIG, {})
    db = load(CODES, {"codes": []})
    seen: list[str] = load(SEEN, [])
    channel_ids: dict[str, str] = load(CHANNEL_IDS, {})
    channels: dict[str, dict] = load(CHANNELS, {})
    max_age = cfg.get("max_age_days", 180)
    today = datetime.now(timezone.utc).date()
    blocked = blocked_pattern(cfg.get("blocked_keywords", []))

    offers: list[dict] = load(OFFERS, [])
    # Apply the latest corrections of brands.json and config.json to the codes already saved.
    db["codes"] = refresh(db["codes"], BrandBook(), blocked)

    api = None if args.export_only else use_key(os.environ.get("YOUTUBE_KEY", ""))

    # Step 0: what the visitors of the site searched for.
    # 0. Ce que les visiteurs du site ont cherché.
    demand = fetch_demand(os.environ.get("RECHERCHES_URL", ""), os.environ.get("RECHERCHES_CLE", ""))
    asked_for = demand["recherches"]

    if not args.export_only:
        # Step 1: which channels to read? Those of the config (followed), those that visitors asked for
        # (asked), the faithful ones (loyal), those found by search (searched).
        # 1. Quelles chaînes lire ?
        todo = [r for r in cfg["channels"] if r not in channel_ids]
        with ThreadPoolExecutor(4) as pool:
            channel_ids.update({r: cid for r, cid in zip(todo, pool.map(resolve_channel_id, todo)) if cid})
        followed = [channel_ids[r] for r in cfg["channels"] if r in channel_ids]
        asked, about = look_up(asked_for, cfg, blocked) if asked_for else ({}, [])
        for cid, info in asked.items():
            channels.setdefault(cid, {}).update(info)
        loyal = to_follow(channels, cfg["follow"])
        searched: list[str] = []
        if not args.no_search:
            jobs = [(q, m["country"], lang) for lang, m in cfg["markets"].items() for q in m["queries"]]
            # One third of the searches per day: the filter changes with the date.
            filters = SEARCH_FILTERS if args.full_search else (SEARCH_FILTERS[today.toordinal() % len(SEARCH_FILTERS)],)
            # With the key: a different part of the list each day, to stay within the quota.
            if api:  # un morceau différent de la liste chaque jour
                start = today.toordinal() * SEARCHES_PER_DAY % len(jobs)
                jobs = (jobs[start:] + jobs[:start])[:SEARCHES_PER_DAY]
                filters = filters[:1]
            searched = search_channels(jobs, cfg.get("search_per_query", 30), filters)
        log(f"chaînes : {len(followed)} choisies, {len(loyal)} fidèles, {len(searched)} trouvées par recherche, "
            f"{len(asked)} youtubeurs demandés par les visiteurs")

        # Step 2: read their recent videos. A video found twice counts once, thanks to its id.
        # 2. Lire leurs vidéos récentes.
        videos = {v.video_id: v for v in fetch_channels([*followed, *loyal, *about, *searched])}
        history: dict[str, str] = load(HISTORY, {})
        # Feeds stop at 15 videos: the API adds the last 6 months, once per channel.
        if api:  # les flux s'arrêtent à 15 vidéos : l'API complète avec les 6 derniers mois, une fois par chaîne
            todo = [c for c in dict.fromkeys([*followed, *loyal]) if c not in history]
            old, read = api.histories(todo, (today - timedelta(days=max_age)).isoformat(), HISTORY_UNITS)
            for v in old:
                videos.setdefault(v["video_id"], Video(**v))
            history.update(dict.fromkeys(read, today.isoformat()))
            log(f"API : {len(old)} vidéos des 6 derniers mois lues sur {len(read)} chaînes, encore {len(todo) - len(read)} à lire")
        if not videos:
            log("aucune vidéo lue : YouTube est injoignable, la base n'est pas modifiée")
            return 1
        cutoff = (today - timedelta(days=max_age)).isoformat()
        done = set() if args.rescan else set(seen)
        # Only the videos not read yet and recent enough.
        new = [v for v in videos.values() if v.video_id not in done and v.published[:10] >= cutoff]

        # Step 3: extract and merge.
        # 3. Extraire, fusionner.
        found = extract_all(new, cfg, blocked)
        db["codes"] = merge(db["codes"], found, max_age)
        offers = merge_offers(offers, extract_links(new, cfg, blocked), db["codes"], max_age)
        if api:
            # With the key: read all the quoted videos again, and remove the codes that their YouTuber has
            # taken down.
            texts = api.texts(s["video_id"] for e in [*db["codes"], *offers] for s in e["sources"])
            before = len(db["codes"]), len(offers)
            db["codes"], offers = verify(db["codes"], texts), verify(offers, texts)
            log(f"API : {len(texts)} vidéos vérifiées, {before[0] - len(db['codes'])} codes et {before[1] - len(offers)} offres retirés par leur youtubeur")
        save(OFFERS, offers)
        log(f"{len(videos)} vidéos lues, {len(new)} nouvelles, {len(found)} codes trouvés → base de {len(db['codes'])} codes")
        known = set(seen)
        seen = (seen + [v.video_id for v in new if v.video_id not in known])[-MAX_SEEN:]

        # Save right away: if what follows is interrupted, nothing is lost.
        # On enregistre tout de suite : si la suite est coupée, rien n'est perdu.
        update_channels(channels, db["codes"], offers)
        save_codes(db["codes"])
        save(SEEN, seen)
        save(CHANNEL_IDS, channel_ids)
        save_channels(channels)
        if api:
            save(HISTORY, history)

        # Step 4: subscribers and country of the channels that give codes.
        # 4. Abonnés et pays des chaînes qui donnent des codes.
        look = [c for c, i in channels.items() if i.get("codes") or i.get("offers") or i.get("asked")] if api else \
            to_look_up(channels, today.isoformat(), cfg["follow"]["look_up_per_run"])
        infos = channel_infos(look)
        for cid, info in infos.items():
            channels[cid].update(info, checked=today.isoformat())
        log(f"{len(infos)} fiches de chaînes lues sur {len(look)}" + (f" ; quota utilisé : {api.units} unités, {api.searches} recherches" if api else ""))
        save_channels(channels)

    # Step 5: public list of requests, then files of the site.
    # 5. Base publique des demandes, puis fichiers du site.
    if asked_for:
        save(DEMANDS, confirmed(asked_for, db["codes"], channels, load(DEMANDS, {})))
    # The channels chosen in the config are always shown, even small ones.
    cfg["_always"] = set(channel_ids.values())
    index = export(db["codes"], channels, cfg, SITE_DATA, demand["copies"], offers, demand["votes"])
    log(f"site : {index['total']} codes, {index['offers']} offres sans code, {index['brands']} marques, {index['people']} youtubeurs, pays {index['countries']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
