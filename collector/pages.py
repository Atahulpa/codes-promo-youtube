"""Le site dans chaque langue, et une vraie page par marque et par youtubeur (pour les moteurs de recherche et les liens
partagés).

python -m collector.pages : à lancer après la collecte, juste avant de publier. Ces pages ne sont pas gardées dans git.
Elles reprennent site/index.html et les textes de site/langues/ : app.js s'y branche ensuite et les rend interactives.

The site in each language, and a real page per brand and per YouTuber (for search engines and shared links).

python -m collector.pages: run it after the collection, just before publishing. These pages are not kept in git. They
reuse site/index.html and the texts of site/langues/: app.js then takes over and makes them interactive.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import defaultdict
from datetime import date
from html import escape
from pathlib import Path

from .__main__ import CONFIG, ROOT, load
from .export import ABOUT, slug
from .extract import PARTNER

SITE = ROOT / "site"
HOME = load(CONFIG, {})["site_url"].rstrip("/") + "/"
# Le français est à la racine du site, les autres langues dans leur dossier (même liste que LANGS dans app.js).
# French is at the root of the site, the other languages in their own folder (same list as LANGS in app.js).
LANGS = ("fr", "en", "es", "de", "it", "pt", "pl", "nl")
FOLDERS = {"brand": "brand", "person": "youtuber", "cat": "category"}
FOLDERS_FR = {"brand": "marque", "person": "youtubeur", "cat": "categorie"}

_AMOUNT = re.compile(r"(-?)(\d[\d.,]*)\s?(%|€|R\$|\$|£|zł)")
_FIXED = {PARTNER: "partner", "Livraison offerte": "shipping", "Réduction exclusive": "exclusive"}


class Language:
    """Texts of one language. Same rules as t(), p() and offer() in app.js: change both together."""

    def __init__(self, code: str):
        self.code = code
        self.data = json.loads((SITE / "langues" / f"{code}.json").read_text(encoding="utf-8"))
        self.texts, self.when, self.months = self.data["texts"], self.data["when"], self.data["months"]
        about = ABOUT if code == "fr" else ABOUT.with_name(f"about.{code}.json")
        self.about = json.loads(about.read_text(encoding="utf-8")) if about.exists() else {}
        self.folders = FOLDERS_FR if code == "fr" else FOLDERS
        self.prefix = "" if code == "fr" else f"{code}/"  # dossier de la langue dans l'adresse

    def t(self, key: str, **values) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), self.texts[key])

    def p(self, key: str, n: int) -> str:
        """Text with a number: singular or plural (three forms in Polish)."""
        forms = self.texts[key]
        if self.code == "pl":
            i = 0 if n == 1 else 1 if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else 2
        else:
            i = 0 if n == 1 or (n == 0 and self.code in ("fr", "pt")) else 1
        return forms[i].replace("{n}", str(n))

    def category(self, name: str) -> str:
        return self.data["categories"].get(name, name)

    def amount(self, x: str) -> str:
        m = _AMOUNT.fullmatch(x)
        if not m:
            return x
        sign, n, unit = "−" if m[1] else "", m[2], m[3]
        if unit not in ("%", "zł") and self.code in ("en", "pt", "nl"):
            return sign + unit + n
        return sign + n + ("" if unit == "%" and self.code not in ("fr", "es", "de") else "\u00a0") + unit

    def offer(self, discount: str) -> str:
        """« Jusqu'à -20% » -> "up to −20%"."""
        out = []
        for x in (discount or "").split(" + "):
            if x in _FIXED:
                out.append(self.t(_FIXED[x]))
                continue
            upto, what, free = re.fullmatch(r"(?i)(jusqu'à )?(.*?)( offerts?)?", x).groups()
            if m := re.fullmatch(r"(\d+) mois", what):
                x = self.p("free_months", int(m[1]))
            else:
                x = self.amount(what)
                x = self.t("free", x=x) if free else x
            out.append(self.t("upto", x=x) if upto else x)
        return " + ".join(out)


def strength(c: dict, home: str) -> tuple:
    """Pour choisir la réduction du titre : un pourcentage net d'abord, le plus grand.

    To choose the discount of the title: a clear percentage first, the largest one.
    """
    m = re.fullmatch(r"-(\d+)\s?(%|€)", c["discount"])
    return (bool(c.get("code")), bool(m), home in c["countries"], int(m.group(1)) if m else 0)


def row(c: dict, lang: Language, with_brand: bool) -> str:
    """One line of the page: code, discount, condition, YouTubers."""
    who = ", ".join(dict.fromkeys(s["c"] for s in c["sources"]))
    parts = [c["brand"] if with_brand else "", lang.offer(c.get("discount")), lang.when.get(c.get("when")) or c.get("detail") or "", lang.t("given_by", x=who)]
    return f'<li><strong>{escape(c.get("code") or lang.t("no_code"))}</strong>{lang.t("colon")}{escape(", ".join(p for p in parts if p))}</li>'


def translate(html: str, lang: Language) -> str:
    """Put the texts of a language in a page: data-t = content of the element, data-ta = its attributes."""
    if lang.code == "fr":
        return html
    # Texts starting with m_ (legal page) contain links: they are ours, so they are kept as HTML.
    text = lambda key: lang.t(key) if key.startswith("m_") else escape(lang.t(key), quote=False)
    html = re.sub(r'(<(\w+)[^<>]*\bdata-t="(\w+)"[^<>]*>).*?(</\2>)', lambda m: m[1] + text(m[3]) + m[4], html, flags=re.S)

    def attributes(m: re.Match) -> str:
        tag = m[0]
        for name, key in (pair.split(":") for pair in m[1].split(",")):
            tag = re.sub(rf' {name}="[^"]*"', lambda _: f' {name}="{escape(lang.t(key))}"', tag)
        return tag
    html = re.sub(r'<[^<>]*\bdata-ta="([^"]+)"[^<>]*>', attributes, html)
    return html.replace('<html lang="fr"', f'<html lang="{lang.code}"').replace("/partage.jpg", f"/partage-{lang.code}.jpg").replace("langues/fr.json", f"langues/{lang.code}.json")


def page(template: str, lang: Language, base: str, url: str, title: str, text: str, others: dict[str, str], heading: str = "", body: str | None = None) -> str:
    """Turn the home page (already translated) into another page: title, description, addresses, content.
    `others`: the same page in each language where it exists. body = None: home page.
    WARNING: it looks for exact pieces of index.html (<!--tete-->, <!--langues-->, id="title", id="results"...). If you
    change them there, change them here.
    """
    head = (f'<link rel="canonical" href="{escape(url)}">\n  <meta property="og:type" content="website">\n  <meta property="og:locale" content="{lang.t("og_locale")}">\n'
            f'  <meta property="og:title" content="{escape(title)}">\n  <meta property="og:description" content="{escape(text)}">\n'
            f'  <meta property="og:url" content="{escape(url)}">\n')
    if len(others) > 1:
        head += "".join(f'  <link rel="alternate" hreflang="{code}" href="{escape(u)}">\n' for code, u in others.items())
    out = re.sub(r"<!--tete-->.*?<!--/tete-->\n", lambda _: head, template, flags=re.S)
    out = re.sub(r"<title>.*?</title>", lambda _: f"<title>{escape(title)}</title>", out)
    out = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m.group(1) + escape(text), out)
    out = out.replace(f'<html lang="{lang.code}">', f'<html lang="{lang.code}" data-base="{base}">')
    out = re.sub(r"<!--langues-->(.*?)<!--/langues-->", lambda m: re.sub(r'href="([^"]*)" lang="(\w+)"', lambda a: f'href="{escape(others.get(a[2]) or HOME + ("" if a[2] == "fr" else a[2] + "/"))}" lang="{a[2]}"', m[1]), out)
    out = re.sub(r'(href|src)="(style\.css|app\.js|favicon\.svg|langues/|data/index\.json)', rf'\1="{base}\2', out)
    out = out.replace('href="./"', f'href="{base}{lang.prefix}"').replace('href="mentions.html"', f'href="{base}{lang.prefix}mentions.html"')
    if body is None:
        return out
    out = re.sub(r'(<h1 id="title"[^>]*>).*?(</h1>)', lambda m: m.group(1) + heading + m.group(2), out)
    out = out.replace('<header id="hero" class="hero">', '<header id="hero" class="hero mini">')
    return out.replace('<div id="results" class="grid"></div>', f'<div id="results" class="grid"><ul class="plain">{body}</ul></div>')


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    """Write the folder of each language, the brand, YouTuber and category folders, then 404.html and sitemap.xml."""
    cfg = load(CONFIG, {})
    template, legal = ((SITE / name).read_text(encoding="utf-8") for name in ("index.html", "mentions.html"))
    codes = {}
    for market in cfg["markets"]:
        data = json.loads((SITE / "data" / f"codes-{market}.json").read_text(encoding="utf-8"))
        codes.update({c["id"]: c for c in [*data["codes"], *data["offers"]]})
    newest = sorted(codes.values(), key=lambda c: c["last_seen"], reverse=True)
    today = date.today()

    # Start from empty folders: a brand without codes loses its page.
    for old in (*FOLDERS_FR.values(), *LANGS[1:]):
        shutil.rmtree(SITE / old, ignore_errors=True)

    # 1. Ce qui existe dans chaque langue. Le français garde une page pour tout ; les autres langues, pour les marques et
    #    les youtubeurs de leurs pays seulement, sinon il y aurait 36 000 pages presque vides.
    # 1. What exists in each language. French keeps a page for everything; the other languages only for the brands and
    #    YouTubers of their countries, otherwise there would be 36,000 almost empty pages.
    languages = {code: Language(code) for code in LANGS}
    groups: dict[str, dict[tuple[str, str], tuple[str, list]]] = {}
    where: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)  # (kind, name) -> language -> address
    for code, lang in languages.items():
        countries = cfg["markets"][code]["countries"]
        mine = [c for c in newest if code == "fr" or set(c["countries"]) & set(countries)]
        # Codes of the first country of the language first.
        mine.sort(key=lambda c: (not c.get("code"), countries[0] not in c["countries"]))
        found: dict[tuple[str, str], list] = defaultdict(list)
        for c in mine:
            found["brand", c["brand"]].append(c)
            found["cat", c["category"]].append(c)
            for name in dict.fromkeys(s["c"] for s in c["sources"]):
                found["person", name].append(c)
        groups[code], done = {}, set()
        for (kind, name), items in found.items():
            s = slug(lang.category(name) if kind == "cat" else name)
            path = f"{lang.prefix}{lang.folders[kind]}/{s}/"
            if s and path not in done:
                done.add(path)
                groups[code][kind, name] = (path, items)
                where[kind, name][code] = HOME + path

    # 2. Les pages.  2. The pages.
    urls = []
    homes = {code: HOME + lang.prefix for code, lang in languages.items()}
    for code, lang in languages.items():
        t, p, home = lang.t, lang.p, cfg["markets"][code]["countries"][0]
        month = f"{lang.months[today.month - 1]} {today.year}"
        local = translate(template, lang)
        urls.append(homes[code])
        if code != "fr":
            write(SITE / code / "index.html", page(local, lang, "../", homes[code], t("site"), t("description"), homes))
            notice = translate(legal, lang).replace('href="./"', f'href="../{lang.prefix}"')
            notice = re.sub(r"<title>.*?</title>", lambda _: f'<title>{escape(t("mentions_link"))} | {escape(t("site"))}</title>', notice)
            write(SITE / code / "mentions.html", re.sub(r'href="(style\.css|favicon\.svg)', r'href="../\1', notice))
        for (kind, name), (path, items) in groups[code].items():
            # k: codes, l: partner links, o: offers. n becomes "3 codes et 1 offre sans code".
            k = sum(bool(c.get("code")) for c in items)
            l = sum(c.get("discount") == PARTNER for c in items)
            o = len(items) - k - l
            n = [x for x in (k and p("codes", k), o and p("offers", o), l and p("partners", l)) if x]
            n = t("and").join([", ".join(n[:-1]), n[-1]] if n[1:] else n)
            shown = lang.category(name) if kind == "cat" else name
            shops = ", ".join(list(dict.fromkeys(c["brand"] for c in items))[:4])
            # Texts of the three kinds of pages: title of the tab, description for search engines, heading.
            if kind == "brand":
                best = max((c for c in items if c.get("discount") and c["discount"] != PARTNER), key=lambda c: strength(c, home), default={})
                heading, more = "brand_h" if k else "offer_h", lang.offer(best.get("discount"))
                text = f'{lang.about.get(name, "")} {t("page_brand", n=n, x=name)}'.strip()
            else:
                heading, more = ("cat_h", shops) if kind == "cat" else ("channel_h", shops)
                text = t("page_cat" if kind == "cat" else "page_channel", n=n, x=shown, shops=shops)
            title = f'{t(heading, x=shown)}{t("colon") + more if more else ""} ({month})'
            body = "".join(row(c, lang, kind != "brand") for c in items[:60])
            base = "../" * path.count("/")
            write(SITE / path / "index.html", page(local, lang, base, HOME + path, title, text, where[kind, name],
                                                   t(heading, x="\0").replace("\0", f"<mark>{escape(shown)}</mark>"), body))
            urls.append(HOME + path)

    # 3. Page d'erreur : elle sert toutes les langues (app.js la traduit) et ouvre les marques sans page.
    # 3. Error page: it serves every language (app.js translates it) and opens the brands without a page.
    french = languages["fr"]
    lost = page(template, french, re.sub(r"^https?://[^/]+", "", HOME), HOME, french.t("site"), french.t("description"), homes, french.t("site"), "")
    write(SITE / "404.html", lost.replace("<head>", '<head>\n  <meta name="robots" content="noindex">', 1))
    lines = "".join(f"<url><loc>{escape(u)}</loc><lastmod>{today}</lastmod></url>\n" for u in urls)
    write(SITE / "sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{lines}</urlset>\n')
    print(f"{len(urls) - 1} pages écrites, dont " + ", ".join(f"{code} {len(groups[code])}" for code in LANGS))


if __name__ == "__main__":
    main()
