"""Dessine les pubs dans chaque langue : python outils/pubs.py (il faut Google Chrome sur le Mac).

- presentation/pubs/<langue>/WhatsApp.pdf : toute la page est un lien vers le site
- presentation/pubs/<langue>/YouTube.png : image pour un post (le lien va dans le texte du post)
- site/partage.jpg, site/partage-<langue>.jpg : image qui s'affiche quand on colle le lien quelque part
Les phrases sont dans site/langues/<langue>.json, partie "ad".

Draws the ads in each language (needs Google Chrome on the Mac). The sentences are in site/langues/<language>.json,
part "ad".
"""
import base64
import json
import re
import subprocess
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SITE = "https://atahulpa.github.io/codes-promo-youtube/"
LANGS = ("fr", "en", "es", "de", "it", "pt", "pl", "nl")
COLOURS, OFF = ("#f9cfe0", "#c8e6f9", "#dcf8c6"), (20, 20, 10)
CSS = """*{box-sizing:border-box;margin:0}body{background:#ffd21f;color:#1d1626;font-family:Archivo;-webkit-print-color-adjust:exact}
a.page{display:flex;flex-direction:column;color:inherit;text-decoration:none;position:relative;overflow:hidden}
.logo{display:flex;align-items:center;gap:.6em;font-weight:750}.logo svg{width:2em;height:1.4em}
h1{font-weight:850;font-stretch:125%;line-height:1.04;letter-spacing:-.015em;text-wrap:balance}.sub{font-weight:500;line-height:1.35;text-wrap:pretty}.sub b{font-weight:800}
.fan{display:flex;justify-content:center}.tk{flex:none;border-radius:26px;background:#f4f0f8;box-shadow:0 12px 0 -2px rgb(29 22 38/.18)}
.tk div{border-radius:26px 26px 0 0;padding:.75em .95em .5em;border-bottom:5px dashed #ffd21f;font-weight:750}.tk strong{display:block;font-size:2.5em;font-weight:900;font-stretch:125%;line-height:1.15;white-space:nowrap}
.tk p{margin:.85em .8em 1em;background:#ffd21f;border-radius:12px;padding:.6em .7em;display:flex;justify-content:space-between;font-weight:600}.tk p b{font-weight:850}
.go{background:#d3122a;color:#fff;border-radius:24px;text-align:center;font-weight:750}.url{text-align:center;font-weight:750}"""
LOGO = '<svg viewBox="0 0 40 28"><path fill="#1d1626" d="M4 0h32a4 4 0 0 1 4 4v6a4 4 0 0 0 0 8v6a4 4 0 0 1-4 4H4a4 4 0 0 1-4-4v-6a4 4 0 0 0 0-8V4a4 4 0 0 1 4-4z"/><path fill="#ffd21f" d="M16 8l10 6-10 6z"/></svg>'


def font() -> str:
    """Archivo, inside the file: Chrome sometimes prints before a web font has arrived."""
    get = lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"}), timeout=20).read()
    css = get("https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..900&display=block").decode()
    out = ""
    for subset, block in re.findall(r"/\* ([\w-]+) \*/\s*(@font-face \{.*?\})", css, re.S):
        if subset in ("latin", "latin-ext"):
            url = re.search(r"url\((https[^)]+)\)", block)[1]
            out += block.replace(url, "data:font/woff2;base64," + base64.b64encode(get(url)).decode())
    return out


def pages(code: str) -> dict[str, tuple[int, int, str]]:
    """The three formats: name -> width, height, content."""
    data = json.loads((ROOT / "site/langues" / f"{code}.json").read_text(encoding="utf-8"))
    t, (count, rest, free, button, names) = data["texts"], data["ad"]
    address = SITE + ("" if code == "fr" else f"{code}/")
    space = "\u00a0" if code in ("fr", "es", "de") else ""
    title = escape(t["title"])
    sub = f'<b>{escape(count)}</b> {escape(rest)} <b style="white-space:nowrap">{escape(free)}</b>'
    logo = lambda size: f'<div class="logo" style="font-size:{size}px">{LOGO}{escape(t["logo"])}</div>'

    def ticket(i: int, turn: float, size: int, style: str) -> str:
        return (f'<div class="tk" style="font-size:{size}px;width:{size * 11.6}px;transform:rotate({turn}deg);{style}"><div style="background:{COLOURS[i]}">{escape(names[i])}'
                f'<strong>−{OFF[i]}{space}%</strong></div><p><b>CODE</b><span>{escape(t["copy"])}</span></p></div>')
    fan = lambda size: '<div class="fan">' + ticket(0, -6, size, "margin-right:-22px") + ticket(1, 5, size, "") + ticket(2, -4, size, "margin-left:-22px") + "</div>"
    link = f'<a class="page" href="{address}" style="width:%dpx;height:%dpx;padding:%s">%s</a>'
    short = address.removeprefix("https://").rstrip("/")
    long = len(t["title"]) > 66  # titres longs : un peu plus petits
    return {
        "WhatsApp": (1080, 1350, link % (1080, 1350, "62px 68px 48px", logo(32) + f'<h1 style="font-size:{72 if long else 78}px;margin:52px 0 32px">{title}</h1><p class="sub" style="font-size:35px;margin-bottom:auto">{sub}</p>'
                     + fan(28) + f'<div class="go" style="font-size:44px;padding:28px;margin:auto 0 22px">{escape(button)}</div><div class="url" style="font-size:28px">{short}</div>')),
        "YouTube": (1080, 1080, link % (1080, 1080, "56px 68px 0", logo(31) + f'<h1 style="font-size:{64 if long else 69}px;margin:40px 0 26px">{title}</h1><p class="sub" style="font-size:32px;margin-bottom:auto">{sub}</p>'
                    + fan(27) + f'<div class="url" style="font-size:33px;background:#1d1626;color:#ffd21f;margin:auto -68px 0;padding:24px">{short}</div>')),
        "partage": (1200, 630, link % (1200, 630, "60px 68px", logo(31) + f'<div style="width:660px"><h1 style="font-size:{50 if long else 55}px;margin:38px 0 24px">{title}</h1><p class="sub" style="font-size:27px">{sub}</p></div>'
                    + ticket(0, 6, 28, "position:absolute;right:72px;top:62px") + ticket(2, -5, 28, "position:absolute;right:50px;top:312px"))),
    }


def draw(code: str, css: str, tmp: Path) -> None:
    folder = ROOT / "presentation/pubs" / code
    folder.mkdir(parents=True, exist_ok=True)
    for name, (w, h, body) in pages(code).items():
        html = tmp / f"{code}-{name}.html"
        html.write_text(f'<!DOCTYPE html><html lang="{code}"><meta charset="utf-8"><title>{name}</title><style>{css}{CSS}@page{{size:{w}px {h}px;margin:0}}</style><body>{body}</body></html>', encoding="utf-8")
        shot = tmp / f"{code}-{name}.png"
        run = lambda *options: subprocess.run([CHROME, "--headless=new", f"--user-data-dir={tmp / ('chrome-' + code)}", "--hide-scrollbars", *options, html.as_uri()], check=True, capture_output=True, timeout=60)
        if name == "WhatsApp":
            run("--no-pdf-header-footer", f"--print-to-pdf={folder / 'WhatsApp.pdf'}")
        run(f"--window-size={w},{h}", f"--screenshot={shot}")
        if name == "YouTube":
            shot.replace(folder / "YouTube.png")
        elif name == "partage":
            target = ROOT / "site" / ("partage.jpg" if code == "fr" else f"partage-{code}.jpg")
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82", str(shot), "--out", str(target)], check=True, capture_output=True)
        else:
            shot.unlink()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        style = font()
        list(pool.map(lambda code: draw(code, style, Path(tmp)), LANGS))
    print("pubs dessinées :", ", ".join(LANGS))
