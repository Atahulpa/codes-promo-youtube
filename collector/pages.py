"""Une vraie page par marque et par youtubeur (pour les moteurs de recherche et les liens partagés).

python -m collector.pages : à lancer après la collecte, juste avant de publier. Ces pages ne sont pas gardées dans git.
Elles reprennent site/index.html : app.js s'y branche ensuite et les rend interactives.

A real page per brand and per YouTuber (for search engines and shared links).

python -m collector.pages: run it after the collection, just before publishing. These pages are not kept in
git. They reuse site/index.html: app.js then takes over and makes them interactive.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import defaultdict
from datetime import date
from html import escape

from .__main__ import CONFIG, ROOT, load
from .export import ABOUT, slug
from .extract import PARTNER

SITE = ROOT / "site"
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


def discount(c: dict) -> str:
    """Discount ready to print: real minus sign, and no line break between the number and its unit."""
    return re.sub(r"(\d)\s?(?=[%€])", "\\1\u00a0", re.sub(r"-(?=\d)", "−", c.get("discount") or ""))


def strength(c: dict) -> tuple:
    """Pour choisir la réduction du titre : un pourcentage net d'abord, le plus grand.

    To choose the discount of the title: a clear percentage first, the largest one.
    """
    d = c["discount"]
    m = re.fullmatch(r"-(\d+)\s?(%|€)", d)
    return (bool(c.get("code")), bool(m), "FR" in c["countries"], int(m.group(1)) if m else 0)


def row(c: dict, with_brand: bool) -> str:
    """One line of the page: code, discount, condition, YouTubers."""
    who = ", ".join(dict.fromkeys(s["c"] for s in c["sources"]))
    parts = [escape(c["brand"]) if with_brand else "", escape(discount(c)), escape(c.get("detail") or ""), f"donné par {escape(who)}"]
    return f'<li><strong>{escape(c.get("code") or "Offre sans code")}</strong> : {", ".join(p for p in parts if p)}</li>'


def page(template: str, base: str, url: str, title: str, text: str, heading: str, body: str) -> str:
    """Turn the home page into another page: title, description, addresses, content.
    WARNING: it looks for exact pieces of index.html (<!--tete-->, id="title", id="results"...). If you
    change them there, change them here.
    """
    head = (f'<link rel="canonical" href="{escape(url)}">\n  <meta property="og:type" content="website">\n  <meta property="og:locale" content="fr_FR">\n'
            f'  <meta property="og:title" content="{escape(title)}">\n  <meta property="og:description" content="{escape(text)}">\n'
            f'  <meta property="og:url" content="{escape(url)}">\n')
    out = re.sub(r"<!--tete-->.*?<!--/tete-->\n", lambda _: head, template, flags=re.S)
    out = re.sub(r"<title>.*?</title>", lambda _: f"<title>{escape(title)}</title>", out)
    out = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m.group(1) + escape(text), out)
    out = out.replace('<html lang="fr">', f'<html lang="fr" data-base="{base}">')
    out = re.sub(r'(href|src)="(style\.css|app\.js|favicon\.svg|mentions\.html|data/index\.json)', rf'\1="{base}\2', out).replace('href="./"', f'href="{base}"')
    out = re.sub(r'(<h1 id="title">).*?(</h1>)', lambda m: m.group(1) + heading + m.group(2), out)
    out = out.replace('<header id="hero" class="hero">', '<header id="hero" class="hero mini">')
    return out.replace('<div id="results" class="grid"></div>', f'<div id="results" class="grid"><ul class="plain">{body}</ul></div>')


def main() -> None:
    """Write the brand, YouTuber and category folders, then 404.html and sitemap.xml."""
    cfg = load(CONFIG, {})
    home = cfg["site_url"].rstrip("/") + "/"
    template = (SITE / "index.html").read_text(encoding="utf-8")
    codes = {c["id"]: c for lang in cfg["markets"] for c in json.loads((SITE / "data" / f"codes-{lang}.json").read_text(encoding="utf-8"))["codes"]}
    codes.update({o["id"]: o for lang in cfg["markets"] for o in json.loads((SITE / "data" / f"codes-{lang}.json").read_text(encoding="utf-8"))["offers"]})
    about = json.loads(ABOUT.read_text(encoding="utf-8"))
    brands, people, cats = defaultdict(list), defaultdict(list), defaultdict(list)
    newest = sorted(codes.values(), key=lambda c: c["last_seen"], reverse=True)
    # French codes first.
    for c in sorted(newest, key=lambda c: (not c.get("code"), "FR" not in c["countries"])):  # les codes français d'abord
        brands[c["brand"]].append(c)
        cats[c["category"]].append(c)
        for name in dict.fromkeys(s["c"] for s in c["sources"]):
            people[name].append(c)

    today = date.today()
    month = f"{MONTHS[today.month - 1]} {today.year}"
    urls = [home]
    for folder, groups in (("marque", brands), ("youtubeur", people), ("categorie", cats)):
        # Start from an empty folder: a brand without codes loses its page.
        shutil.rmtree(SITE / folder, ignore_errors=True)
        done = set()
        for name, items in groups.items():
            s = slug(name)
            if not s or s in done:
                continue
            done.add(s)
            url = f"{home}{folder}/{s}/"
            # k: codes, p: partner links, o: offers. n becomes "3 codes et 1 offre sans code".
            k = sum(bool(c.get("code")) for c in items)
            p = sum(c.get("discount") == PARTNER for c in items)
            o = len(items) - k - p
            n = [t for t in (k and f'{k} code{"s" * (k > 1)}', o and f'{o} offre{"s" * (o > 1)} sans code', p and f'{p} lien{"s" * (p > 1)} partenaire{"s" * (p > 1)}') if t]
            n = " et ".join([", ".join(n[:-1]), n[-1]] if n[1:] else n)
            # Texts of the three kinds of pages: title of the tab, description for search engines, heading.
            if folder == "marque":
                best = max((c for c in items if c.get("discount") and c["discount"] != PARTNER), key=strength, default={})
                best = discount(best)
                kind = "Code promo" if k else "Offre"
                title = f"{kind} {name}{' : ' + best if best else ''} ({month})"
                text = f"{about.get(name, '')} {n} {name} par des youtubeurs, trouvés dans leurs vidéos.".strip()
                heading = f"{kind} <mark>{escape(name)}</mark>"
            elif folder == "categorie":
                shops = ", ".join(list(dict.fromkeys(c["brand"] for c in items))[:4])
                title = f"Codes promo {name} : {shops} ({month})"
                text = f"{n} par des youtubeurs dans la catégorie {name} : {shops}..."
                heading = f"Codes promo <mark>{escape(name)}</mark>"
            else:
                shops = ", ".join(list(dict.fromkeys(c["brand"] for c in items))[:4])
                title = f"Codes promo de {name} : {shops} ({month})"
                text = f"{n} par {name} dans ses vidéos YouTube : {shops}."
                heading = f"Les codes promo de <mark>{escape(name)}</mark>"
            body = "".join(row(c, folder != "marque") for c in items[:60])
            path = SITE / folder / s / "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page(template, "../../", url, title, text, heading, body), encoding="utf-8")
            urls.append(url)
    root = "/" + home.split("/", 3)[3]
    lost = page(template, root, home, "Codes promo des youtubeurs", "Tous les codes promo que les youtubeurs donnent dans leurs vidéos.", "Codes promo des youtubeurs", "")
    (SITE / "404.html").write_text(lost.replace("<head>", '<head>\n  <meta name="robots" content="noindex">', 1), encoding="utf-8")
    lines = "".join(f"<url><loc>{escape(u)}</loc><lastmod>{today}</lastmod></url>\n" for u in urls)
    (SITE / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{lines}</urlset>\n', encoding="utf-8")
    print(f"{len(urls) - 1} pages écrites")


if __name__ == "__main__":
    main()
