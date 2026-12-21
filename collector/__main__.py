"""Collecte complète : python -m collector [--no-search] [--rescan]"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .extract import detect_lang, extract_codes
from .fetch import WORKERS, Video, fetch_channels, log, resolve_channel_id, resolve_url, search_channels
from .merge import merge

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).with_name("config.json")
CODES = ROOT / "site" / "data" / "codes.json"
SEEN = ROOT / "data" / "seen_videos.json"
CHANNEL_IDS = ROOT / "data" / "channel_ids.json"      # @pseudo de la config -> identifiant
DISCOVERED = ROOT / "data" / "discovered_channels.json"  # chaînes trouvées par la recherche
MAX_SEEN = 40000


def load(path: Path, default):
    """Fichier absent -> valeur par défaut. Fichier abîmé -> erreur, pour ne jamais écraser la base."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def save_codes(codes: list[dict]) -> None:
    """Un code par ligne : fichier léger pour le site, et différences lisibles dans git."""
    CODES.parent.mkdir(parents=True, exist_ok=True)
    rows = ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in codes)
    head = json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(codes)})
    tmp = CODES.with_suffix(".tmp")
    tmp.write_text(f'{head[:-1]}, "codes": [\n{rows}\n]}}\n', encoding="utf-8")
    tmp.replace(CODES)


def blocked_pattern(words: list[str]) -> re.Pattern | None:
    return re.compile(r"(?i)(?<!\w)(?:" + "|".join(words) + r")(?!\w)") if words else None


def extract_all(videos: list[Video], cfg: dict) -> list[tuple[dict, dict]]:
    blocked = blocked_pattern(cfg.get("blocked_keywords", []))

    def one(v: Video):
        try:
            promos = extract_codes(v.description, channel=v.channel, title=v.title, resolve_url=resolve_url,
                                   min_score=cfg.get("min_score", 6), blocked=blocked)
        except Exception as e:  # une description bizarre ne doit pas casser toute la collecte
            log(f"extraction échouée pour {v.video_id} : {e!r}")
            return []
        video = {**v.to_dict(), "lang": detect_lang(v.title + " " + v.description)}
        return [(p.to_dict(), video) for p in promos]

    with ThreadPoolExecutor(WORKERS) as pool:
        return [pair for pairs in pool.map(one, videos) for pair in pairs]


def remember_channels(discovered: dict, found: list[tuple[dict, dict]], known: set[str], limit: int) -> dict:
    """Retient les chaînes françaises qui donnent des codes : elles seront lues chaque jour."""
    for _, v in found:
        cid = v["channel_id"]
        if cid and cid not in known and v["lang"] == "fr":
            last = max(v["published"][:10], discovered.get(cid, {}).get("last_code", ""))
            discovered[cid] = {"name": v["channel"], "last_code": last}
    top = sorted(discovered.items(), key=lambda kv: (kv[1]["last_code"], kv[0]), reverse=True)
    return dict(top[:limit])


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m collector")
    ap.add_argument("--no-search", action="store_true", help="lire seulement les chaînes déjà connues")
    ap.add_argument("--rescan", action="store_true", help="réanalyser aussi les vidéos déjà vues")
    args = ap.parse_args()

    cfg = load(CONFIG, {})
    db = load(CODES, {"codes": []})
    seen: list[str] = load(SEEN, [])
    channel_ids: dict[str, str] = load(CHANNEL_IDS, {})
    discovered: dict[str, dict] = load(DISCOVERED, {})
    max_age = cfg.get("max_age_days", 180)

    # 1. Quelles chaînes lire ?
    todo = [r for r in cfg.get("channels", []) if r not in channel_ids]
    with ThreadPoolExecutor(4) as pool:
        channel_ids.update({r: cid for r, cid in zip(todo, pool.map(resolve_channel_id, todo)) if cid})
    followed = [channel_ids[r] for r in cfg.get("channels", []) if r in channel_ids]
    searched = [] if args.no_search else search_channels(cfg.get("queries", []), cfg.get("search_per_query", 40))
    log(f"chaînes : {len(followed)} suivies, {len(discovered)} découvertes, {len(searched)} trouvées par recherche")

    # 2. Lire leurs vidéos récentes.
    videos = {v.video_id: v for v in fetch_channels([*followed, *discovered, *searched])}
    if not videos:
        log("aucune vidéo lue : YouTube est injoignable, la base n'est pas modifiée")
        return 1
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age)).date().isoformat()
    done = set() if args.rescan else set(seen)
    new = [v for v in videos.values() if v.video_id not in done and v.published[:10] >= cutoff]

    # 3. Extraire, fusionner, enregistrer.
    found = extract_all(new, cfg)
    codes = merge(db["codes"], found, max_age)
    log(f"{len(videos)} vidéos lues, {len(new)} nouvelles, {len(found)} codes trouvés → base de {len(codes)} codes")

    save_codes(codes)
    known = set(seen)
    save(SEEN, (seen + [v.video_id for v in new if v.video_id not in known])[-MAX_SEEN:])
    save(CHANNEL_IDS, channel_ids)
    save(DISCOVERED, remember_channels(discovered, found, set(followed), cfg.get("max_discovered", 500)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
