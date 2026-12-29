"""Collecte complète : python -m collector [--no-search | --full-search] [--rescan] [--export-only]"""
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
                    resolve_url, search_channels)
from .merge import merge, merge_offers, refresh

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).with_name("config.json")
SITE_DATA = ROOT / "site" / "data"
CODES = ROOT / "data" / "codes.json"                  # la base complète (le site en reçoit une version allégée)
SEEN = ROOT / "data" / "seen_videos.json"
CHANNEL_IDS = ROOT / "data" / "channel_ids.json"      # @pseudo de la config -> identifiant
CHANNELS = ROOT / "data" / "channels.json"            # chaînes qui donnent des codes : abonnés, pays...
OFFERS = ROOT / "data" / "offers.json"                # réductions par simple lien, sans code
DEMANDS = ROOT / "data" / "demandes.json"             # marques et youtubeurs cherchés par les visiteurs
MAX_SEEN = 120000


def load(path: Path, default):
    """Fichier absent -> valeur par défaut. Fichier abîmé -> erreur, pour ne jamais écraser la base."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def save_codes(codes: list[dict]) -> None:
    """Un code par ligne : les différences restent lisibles dans git."""
    CODES.parent.mkdir(parents=True, exist_ok=True)
    rows = ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in codes)
    head = json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(codes)})
    tmp = CODES.with_suffix(".tmp")
    tmp.write_text(f'{head[:-1]}, "codes": [\n{rows}\n]}}\n', encoding="utf-8")
    tmp.replace(CODES)


def blocked_pattern(words: list[str]) -> re.Pattern | None:
    return re.compile(r"(?i)(?<!\w)(?:" + "|".join(words) + r")(?!\w)") if words else None


def extract_all(videos: list[Video], cfg: dict, blocked: re.Pattern | None) -> list[tuple[dict, dict]]:
    def one(v: Video):
        try:
            promos = extract_codes(v.description, channel=v.channel, title=v.title, resolve_url=resolve_url,
                                   min_score=cfg.get("min_score", 6), blocked=blocked, published=v.published)
        except Exception as e:  # une description bizarre ne doit pas casser toute la collecte
            log(f"extraction échouée pour {v.video_id} : {e!r}")
            return []
        video = {**v.to_dict(), "lang": detect_lang(v.title + " " + v.description)}
        return [(p.to_dict(), video) for p in promos]

    with ThreadPoolExecutor(3 * WORKERS) as pool:  # surtout de l'attente (liens raccourcis à suivre)
        return [pair for pairs in pool.map(one, videos) for pair in pairs]


def extract_links(videos: list[Video], cfg: dict, blocked: re.Pattern | None, resolve=resolve_url) -> list[tuple[dict, dict]]:
    """Offres sans code, pour les vidéos qui en ont."""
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
    save(CHANNELS, {cid: c for cid, c in sorted(channels.items()) if c.get("codes") or c.get("offers") or c.get("asked")})


def main() -> int:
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
    db["codes"] = refresh(db["codes"], BrandBook(), blocked)

    # 0. Ce que les visiteurs du site ont cherché.
    demand = fetch_demand(os.environ.get("RECHERCHES_URL", ""), os.environ.get("RECHERCHES_CLE", ""))
    asked_for = demand["recherches"]

    if not args.export_only:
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
            filters = SEARCH_FILTERS if args.full_search else (SEARCH_FILTERS[today.toordinal() % len(SEARCH_FILTERS)],)
            searched = search_channels(jobs, cfg.get("search_per_query", 30), filters)
        log(f"chaînes : {len(followed)} choisies, {len(loyal)} fidèles, {len(searched)} trouvées par recherche, "
            f"{len(asked)} youtubeurs demandés par les visiteurs")

        # 2. Lire leurs vidéos récentes.
        videos = {v.video_id: v for v in fetch_channels([*followed, *loyal, *about, *searched])}
        if not videos:
            log("aucune vidéo lue : YouTube est injoignable, la base n'est pas modifiée")
            return 1
        cutoff = (today - timedelta(days=max_age)).isoformat()
        done = set() if args.rescan else set(seen)
        new = [v for v in videos.values() if v.video_id not in done and v.published[:10] >= cutoff]

        # 3. Extraire, fusionner.
        found = extract_all(new, cfg, blocked)
        db["codes"] = merge(db["codes"], found, max_age)
        offers = merge_offers(offers, extract_links(new, cfg, blocked), db["codes"], max_age)
        save(OFFERS, offers)
        log(f"{len(videos)} vidéos lues, {len(new)} nouvelles, {len(found)} codes trouvés → base de {len(db['codes'])} codes")
        known = set(seen)
        seen = (seen + [v.video_id for v in new if v.video_id not in known])[-MAX_SEEN:]

        # On enregistre tout de suite : si la suite est coupée, rien n'est perdu.
        update_channels(channels, db["codes"], offers)
        save_codes(db["codes"])
        save(SEEN, seen)
        save(CHANNEL_IDS, channel_ids)
        save_channels(channels)

        # 4. Abonnés et pays des chaînes qui donnent des codes.
        look = to_look_up(channels, today.isoformat(), cfg["follow"]["look_up_per_run"])
        infos = channel_infos(look)
        for cid, info in infos.items():
            channels[cid].update(info, checked=today.isoformat())
        log(f"{len(infos)} fiches de chaînes lues sur {len(look)}")
        save_channels(channels)

    # 5. Base publique des demandes, puis fichiers du site.
    if asked_for:
        save(DEMANDS, confirmed(asked_for, db["codes"], channels, load(DEMANDS, {})))
    cfg["_always"] = set(channel_ids.values())
    index = export(db["codes"], channels, cfg, SITE_DATA, demand["copies"], offers)
    log(f"site : {index['total']} codes, {index['offers']} offres sans code, {index['brands']} marques, {index['people']} youtubeurs, pays {index['countries']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
