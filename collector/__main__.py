"""Collecte complète : python -m collector [--no-search] [--no-channels]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .extract import extract_codes
from .fetch import fetch_channel_rss, log, resolve_channel_id, resolve_url, search_videos
from .merge import merge

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).with_name("config.json")
CODES = ROOT / "site" / "data" / "codes.json"
SEEN = ROOT / "data" / "seen_videos.json"
CHANNELS = ROOT / "data" / "channel_ids.json"
MAX_SEEN = 20000


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-search", action="store_true", help="ne pas faire la recherche par mots-clés")
    ap.add_argument("--no-channels", action="store_true", help="ne pas lire les chaînes suivies")
    ap.add_argument("--max-search", type=int, help="limite de vidéos de recherche (test rapide)")
    args = ap.parse_args()

    cfg = load(CONFIG, {})
    seen: list[str] = load(SEEN, [])
    seen_set = set(seen)
    channel_ids: dict[str, str] = load(CHANNELS, {})
    videos = []

    if not args.no_channels:
        for ref in cfg.get("channels", []):
            cid = channel_ids.get(ref) or resolve_channel_id(ref)
            if not cid:
                continue
            channel_ids[ref] = cid
            try:
                vids = fetch_channel_rss(cid)
            except Exception as e:
                log(f"RSS {ref} échoué: {e}")
                continue
            new = [v for v in vids if v.video_id not in seen_set]
            log(f"chaîne {ref}: {len(vids)} vidéos, {len(new)} nouvelles")
            videos += new
        save(CHANNELS, channel_ids)

    if not args.no_search and cfg.get("queries"):
        skip = seen_set | {v.video_id for v in videos}
        videos += search_videos(
            cfg["queries"], cfg.get("search_per_query", 40), skip,
            args.max_search or cfg.get("max_new_search_videos", 150),
        )

    blocked = [k.lower() for k in cfg.get("blocked_keywords", [])]
    found = []
    for v in videos:
        text = (v.title + " " + v.description).lower()
        if any(k in text for k in blocked):
            continue  # paris/casino : exclus du site
        try:
            promos = extract_codes(v.description, channel=v.channel, min_score=cfg.get("min_score", 6),
                                   resolve_url=resolve_url, title=v.title)
        except Exception as e:  # une description bizarre ne doit pas casser toute la collecte
            log(f"extraction échouée pour {v.video_id}: {e!r}")
            continue
        for p in promos:
            found.append((p.to_dict(), v.to_dict()))
    log(f"{len(videos)} vidéos analysées → {len(found)} codes trouvés")

    db = load(CODES, {"codes": []})
    codes = merge(db.get("codes", []), found, cfg.get("max_age_days", 180))
    for c in codes:
        c.pop("reasons", None)
        c.pop("context", None)
    save(CODES, {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(codes),
        "codes": codes,
    })
    seen = (seen + [v.video_id for v in videos if v.video_id not in seen_set])[-MAX_SEEN:]
    save(SEEN, seen)
    log(f"base : {len(codes)} codes → {CODES.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
