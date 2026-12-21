"""Extraction des codes promo depuis une description YouTube.

100 % local, sans IA ni API : des regex trouvent des candidats, puis un
score (proximité d'un déclencheur, forme du code, contexte de la ligne,
nom de la chaîne...) décide lesquels sont de vrais codes. La marque est
déduite du lien le plus proche, du dictionnaire brands.json ou du texte.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

BRANDS_FILE = Path(__file__).with_name("brands.json")

# Seuil par défaut : en dessous, le candidat est jeté.
DEFAULT_MIN_SCORE = 6

SHORTENERS = {
    "bit.ly", "tinyurl.com", "geni.us", "cutt.ly", "rebrand.ly", "shorturl.at",
    "lnk.to", "smarturl.it", "t.co", "ow.ly", "is.gd", "buff.ly", "tidd.ly",
    "go.magik.ly", "l.instagram.com", "fas.st", "rb.gy", "s.click.aliexpress.com",
    "urlz.fr", "urlr.me", "onelink.me", "app.link", "linktw.in", "shor.by", "mdsh.io", "kit.co", "glnk.io",
    "howl.me", "shopmy.us", "liketk.it", "ltk.app", "amzlink.to", "a.co", "spoo.me", "dub.sh", "short.gy",
}

# Déclencheurs, du plus long au plus court (l'alternance regex prend le 1er qui matche).
TRIGGER_RE = re.compile(
    r"""(?ix)
    (?<![\w])
    (?:
        code\s+(?:de\s+)?(?:promo(?:tion)?|r[ée]duc(?:tion)?|remise|parrainage|exclusif|sp[ée]cial)
      | code\s+cr[ée]ateur | creator\s+code
      | (?:promo|discount|coupon|voucher)\s+code
      | (?:avec|utilise[zr]?|entre[zr]?|tape[zr]?|use|with|enter|apply)\s+(?:mon\s+|le\s+|my\s+|the\s+|ton\s+)?code
      | coupon | voucher
      | code
    )
    (?![\w])
    (?:\s+(?:est|is|:|=|->|→))?
    """
)

TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{1,24}")
URL_RE = re.compile(r"(?i)\b((?:https?://|www\.)[^\s<>\"'()\[\]]+|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|fr|gg|io|co|eu|net|org|shop|store|app|tv|me|be|ch|de|uk|ly|to|ai|news)(?:/[^\s<>\"'()\[\]]*)?)")

DISCOUNT_PATTERNS = [
    re.compile(r"(?i)(?<![\w.])-\s?(\d{1,2})\s?%"),
    re.compile(r"(?i)(\d{1,2})\s?%\s*(?:de\s+)?(?:r[ée]duc\w*|remise|off|discount|offert|en\s+moins|sur)"),
    re.compile(r"(?i)(?:r[ée]duction|remise|discount|save)\s+(?:de\s+)?(\d{1,2})\s?%"),
    re.compile(r"(?i)(\d{1,4})\s?(?:€|euros?|\$|£)\s*(?:offerts?|de\s+r[ée]duc\w*|de\s+remise|off|en\s+moins|de\s+bonus|gratuits?)"),
    re.compile(r"(?i)(\d{1,2})\s+mois\s+(?:offerts?|gratuits?)"),
    re.compile(r"(?i)(\d{1,2})\s+months?\s+free"),
    re.compile(r"(?i)\b(\d{1,2})\s?%"),
]
FREE_SHIPPING_RE = re.compile(r"(?i)livraison\s+(?:gratuite|offerte)|free\s+shipping|frais\s+de\s+port\s+offerts")

CONTEXT_POSITIVE_RE = re.compile(
    r"(?i)%|€|\$|£|offert|r[ée]duc|remise|discount|\boff\b|gratuit|free|promo|[ée]conomis|save|bonus|exclusi|sponsor|partenaire|partner"
)
CREATOR_CODE_RE = re.compile(r"(?i)cr[ée]ateur|creator|fortnite|item\s*shop|boutique\s+d'objets|support[- ]a[- ]creator")
NOISE_LINE_RE = re.compile(r"(?i)\bqr\s*code|code\s+source|source\s+code|code\s+de\s+la\s+route|code\s+civil|code\s+postal|\bcoder\b|\bcoding\b|code\s+couleur|dress\s*code")

# Mots qui ne sont jamais des codes (comparés en minuscules, sans accents).
STOPWORDS = set("""
a au aux avec ce ces cet cette chez dans de des du elle en est et il je la le les leur lui ma mais me mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous y
ici la-bas voici voila juste aussi bien tres plus moins tout tous toute toutes premier premiere
the a an and or for of on in at to by is are be it its this that with your you my our here there get use using code codes
promo promotion reduction remise discount coupon voucher offre offer offert offerts offerte gratuit gratuite free off
lien link links liens description desc clique click cliquez tap ici below dessous ci-dessous sous
http https www com fr net org html
instagram insta tiktok twitter youtube youtuber twitch discord snapchat snap facebook threads spotify deezer
abonne abonnez abonnes subscribe follow suivez merci thanks thank like partage share commentaire comment
video videos chaine channel live stream replay episode
pour-cent percent pourcent euro euros eur usd dollars
sponsor sponsorise sponsored partenaire partner partenariat collab collaboration pub publicite ad ads
exclusif exclusive special speciale createur creator parrainage referral bonus
site boutique shop store app application commande order panier checkout achat achats
jusqu jusqua until valable valid seulement only first premiers mois month months annee year jours days
nouveau nouvelle new disponible dispo available maintenant now aujourd today
""".split())


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _strip_accents(s.lower()))


@dataclass
class Brand:
    name: str
    domain: Optional[str] = None
    category: str = "Autre"


@dataclass
class PromoCode:
    code: str
    brand: Optional[str]
    brand_domain: Optional[str]
    category: str
    discount: Optional[str]
    link: Optional[str]
    score: int
    context: str
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class BrandBook:
    def __init__(self, path: Path = BRANDS_FILE):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.by_domain: dict[str, dict] = data["brands"]
        self.ignored = set(data.get("ignored_domains", []))
        self.aliases: list[tuple[re.Pattern, str]] = []
        for domain, info in self.by_domain.items():
            for alias in info.get("aliases", []):
                pat = re.compile(r"(?i)(?<![\w])" + re.escape(alias) + r"(?![\w])")
                self.aliases.append((pat, domain))
        # Alias les plus longs d'abord ("holy energy" avant "holy").
        self.aliases.sort(key=lambda x: -len(x[0].pattern))

    @staticmethod
    def domain_of(url: str) -> Optional[str]:
        if not re.match(r"(?i)https?://", url):
            url = "http://" + url
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            return None
        return host[4:] if host.startswith("www.") else host or None

    def _lookup(self, host: str) -> Optional[str]:
        parts = host.split(".")
        for i in range(len(parts) - 1):  # fr.shein.com -> shein.com
            cand = ".".join(parts[i:])
            if cand in self.by_domain:
                return cand
        return None

    def is_ignored(self, host: str) -> bool:
        parts = host.split(".")
        return any(".".join(parts[i:]) in self.ignored for i in range(len(parts) - 1))

    def from_domain(self, host: str) -> Optional[Brand]:
        known = self._lookup(host)
        if known:
            info = self.by_domain[known]
            return Brand(info["name"], known, info.get("category", "Autre"))
        if self.is_ignored(host) or host in SHORTENERS:
            return None
        # Domaine inconnu : on déduit un nom lisible (go.holy-energy.com -> Holy Energy).
        parts = host.split(".")
        label = parts[-2] if len(parts) >= 2 else parts[0]
        if len(parts) >= 3 and parts[-2] in {"co", "com"}:  # xxx.co.uk
            label = parts[-3]
        name = " ".join(w.capitalize() for w in re.split(r"[-_]", label) if w)
        registrable = ".".join(parts[-2:])
        return Brand(name, registrable, "Autre")

    def from_text(self, text: str) -> Optional[Brand]:
        for pat, domain in self.aliases:
            if pat.search(text):
                info = self.by_domain[domain]
                return Brand(info["name"], domain, info.get("category", "Autre"))
        return None


_BRANDBOOK: Optional[BrandBook] = None


def brandbook() -> BrandBook:
    global _BRANDBOOK
    if _BRANDBOOK is None:
        _BRANDBOOK = BrandBook()
    return _BRANDBOOK


def _clean_url(u: str) -> str:
    return u.rstrip(".,;:!?)»”’'\"")


def find_discount(text: str) -> Optional[str]:
    for i, pat in enumerate(DISCOUNT_PATTERNS):
        m = pat.search(text)
        if not m:
            continue
        val = m.group(1)
        if i in (0, 1, 2, 6):
            if not (1 <= int(val) <= 90):
                continue
            return f"-{int(val)}%"
        if i == 3:
            unit = "€" if re.search(r"€|euro", m.group(0), re.I) else ("$" if "$" in m.group(0) else "£")
            return f"{val}{unit} offerts"
        if i in (4, 5):
            return f"{val} mois offerts"
    if FREE_SHIPPING_RE.search(text):
        return "Livraison offerte"
    return None


def _brand_from_words(line: str) -> Optional[Brand]:
    """« chez Holy », « sur Raid », « sponsorisé par Squarespace »..."""
    m = re.search(
        r"(?:chez|sur|on|at|avec|by|from|par|merci\s+[àa]|thanks\s+to|sponsoris[ée]e?\s+par|sponsored\s+by|partenaire\s*:?|d[ée]couvr\w*(?:\s+l'offre)?(?:\s+de)?|offre\s+de)(?:\s+|\s+d'|\s+l')"
        r"([A-Z][\w'&.-]{1,30}(?:\s+[A-Z][\w'&-]{1,30}){0,2})",
        line,
    )
    if not m:
        return None
    name = m.group(1).strip(" .,'")
    if _norm(name) in STOPWORDS or len(_norm(name)) < 2:
        return None
    return Brand(name, None, "Autre")


def _score_token(tok: str, *, position: int, quoted: bool, line: str, channel_norm: str, after_url: bool) -> tuple[int, list[str]]:
    reasons: list[str] = []
    low = _strip_accents(tok.lower())
    if low in STOPWORDS or low.strip("-_") in STOPWORDS:
        return -99, ["mot courant"]
    if tok.isdigit():
        return -99, ["que des chiffres"]
    if re.fullmatch(r"\d{1,2}[:h]\d{2}", tok) or re.fullmatch(r"\d+(?:%|€)", tok):
        return -99, ["horaire/prix"]
    if after_url:
        return -99, ["morceau d'URL"]
    if len(tok) < 3:
        return -99, ["trop court"]

    score = 0
    score += {0: 4, 1: 2, 2: 1}.get(position, 0)
    reasons.append(f"position {position}")
    has_digit = any(c.isdigit() for c in tok)
    has_alpha = any(c.isalpha() for c in tok)
    letters = [c for c in tok if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        score += 2
        reasons.append("majuscules")
    elif letters and all(c.islower() for c in letters) and not has_digit:
        score -= 2
        reasons.append("mot en minuscules")
    elif letters and any(c.isupper() for c in letters) and not has_digit:
        score -= 3  # "AdGuard", "Saisis" : plutôt un nom/verbe qu'un code
        reasons.append("casse mixte sans chiffre")
    if has_digit and has_alpha:
        score += 2
        reasons.append("lettres+chiffres")
    if quoted:
        score += 2
        reasons.append("mis en évidence")
    if CONTEXT_POSITIVE_RE.search(line):
        score += 2
        reasons.append("contexte promo")
    if channel_norm and len(channel_norm) >= 3:
        tn = _norm(tok)
        if channel_norm in tn or (len(tn) >= 4 and tn.rstrip("0123456789") and tn.rstrip("0123456789") in channel_norm):
            score += 3
            reasons.append("nom de la chaîne")
    if len(tok) == 3:
        score -= 1
    if len(tok) > 20:
        score -= 2
    return score, reasons


def _links(ctx: str, bb: "BrandBook", resolve_url) -> list[tuple[str, str]]:
    out = []
    for um in URL_RE.finditer(ctx):
        url = _clean_url(um.group(1))
        if not url.lower().startswith("http"):
            url = "https://" + url
        host = bb.domain_of(url)
        if not host:
            continue
        if host in SHORTENERS and resolve_url:
            try:
                host = bb.domain_of(resolve_url(url)) or host
            except Exception:
                pass
        out.append((url, host))
    return out


def _looks_like_tracker(host: str) -> bool:
    """Domaines d'affiliation illisibles (c2nwa3.net, hostg.xyz...)."""
    label = host.split(".")[-2] if "." in host else host
    return bool(re.search(r"\d", label)) or host.endswith((".xyz", ".link", ".click")) or len(label) <= 3


def _find_brand(lines: list[str], i: int, bb: "BrandBook", resolve_url, channel_norm: str = "", title_brand: Optional[Brand] = None):
    """Ordre de confiance : domaine connu > nom de marque connu dans le texte >
    domaine inconnu lisible > nom propre après « chez/sur/par... »."""
    ctxs = _neighbors(lines, i)
    unknown: Optional[tuple[Brand, str]] = None
    for ctx in ctxs:
        for url, host in _links(ctx, bb, resolve_url):
            known = bb._lookup(host)
            if known:
                info = bb.by_domain[known]
                return Brand(info["name"], known, info.get("category", "Autre")), url
            # La marque est parfois cachée dans le sous-domaine/chemin (n26-eu.tracker.net)
            b = bb.from_text(url.replace("-", " ").replace(".", " ").replace("/", " "))
            if b:
                return b, url
            own_site = channel_norm and len(channel_norm) >= 4 and (
                channel_norm in _norm(host) or _norm(host.split(".")[-2 if "." in host else 0]) in channel_norm)
            if unknown is None and not own_site and not _looks_like_tracker(host):
                ub = bb.from_domain(host)
                if ub:
                    unknown = (ub, url)
        b = bb.from_text(ctx)
        if b:
            link = unknown[1] if unknown else next((u for u, h in _links(ctx, bb, None) if not bb.is_ignored(h)), None)
            return b, link
    if title_brand:
        return title_brand, (unknown[1] if unknown else None)
    if unknown:
        return unknown
    for ctx in ctxs[:3]:
        b = _brand_from_words(ctx)
        if b:
            return b, None
    return None, None


TITLE_BRAND_RE = re.compile(
    r"(?i)(?:code\s+promo|promo\s*code|coupon\s+code|code\s+de\s+r[ée]duction|coupon|discount\s+code)\s+"
    r"(?-i:((?:[A-Z0-9]|[a-z]{1,3}[A-Z])[\w.+&'-]*(?:\s+(?!Code|Promo|Coupon)[A-Z][\w.+&'-]*){0,2}))"
)


TITLE_NOISE = {"gives", "give", "get", "free", "best", "new", "biggest", "exclusive", "deal", "deals", "insane",
               "secret", "huge", "ultimate", "working", "valid", "today", "2025", "2026", "2027", "here", "que",
               "pour", "gratuit", "meilleur", "nouveau", "exclusif", "valide", "aujourd"}


def brand_from_title(title: str) -> Optional[Brand]:
    """« Code promo Orbit Mobile : -20% » -> Orbit Mobile (vidéos dédiées à une marque)."""
    if not title:
        return None
    bb = brandbook()
    known = bb.from_text(title)
    m = TITLE_BRAND_RE.search(title)
    if not m:
        return None
    name = re.split(r"\s*[(:|\-–—]\s*", m.group(1))[0].strip(" .")
    words = [_strip_accents(w.lower()) for w in name.split()]
    if any(w in TITLE_NOISE for w in words):
        return known
    if known and _norm(known.name).startswith(_norm(name)[:4]):
        return known
    if len(_norm(name)) < 2 or _strip_accents(name.lower()) in STOPWORDS:
        return None
    return Brand(name, None, "Autre")


def guess_category(text: str) -> str:
    for cat, pat in category_patterns():
        if pat.search(text):
            return cat
    return "Autre"


_CAT_PATTERNS: Optional[list] = None


def category_patterns():
    global _CAT_PATTERNS
    if _CAT_PATTERNS is None:
        data = json.loads(BRANDS_FILE.read_text(encoding="utf-8"))
        _CAT_PATTERNS = [
            (cat, re.compile(r"(?i)(?<![\w])(?:" + "|".join(kws) + r")(?![\w])"))
            for cat, kws in data.get("category_keywords", {}).items()
        ]
    return _CAT_PATTERNS


def _neighbors(lines: list[str], i: int) -> list[str]:
    """Ligne courante puis voisines, du plus proche au plus loin."""
    out = [lines[i]]
    for d in (1, -1, 2, -2):
        j = i + d
        if 0 <= j < len(lines) and lines[j].strip():
            out.append(lines[j])
    return out


def extract_codes(
    description: str,
    *,
    channel: str = "",
    min_score: int = DEFAULT_MIN_SCORE,
    resolve_url: Optional[Callable[[str], str]] = None,
    title: str = "",
) -> list[PromoCode]:
    if not description:
        return []
    title_brand = brand_from_title(title)
    bb = brandbook()
    channel_norm = _norm(channel)
    lines = [l.strip() for l in description.replace("\r", "").split("\n")]
    found: dict[str, PromoCode] = {}

    for i, line in enumerate(lines):
        if not line or NOISE_LINE_RE.search(line):
            continue
        candidates: list[tuple[str, int, bool, int]] = []  # token, position, quoted, start

        for m in TRIGGER_RE.finditer(line):
            tail = line[m.end(): m.end() + 60]
            # Code tout seul sur la ligne suivante : "Code promo :\nSQUEEZIE"
            if not TOKEN_RE.search(tail) and i + 1 < len(lines):
                tail = lines[i + 1][:60]
            pos = 0
            for tm in TOKEN_RE.finditer(tail):
                if pos > 2:
                    break
                tok = tm.group(0).strip("-_")
                before = tail[max(0, tm.start() - 1): tm.start()]
                after = tail[tm.end(): tm.end() + 1]
                quoted = bool(before and before in "\"'«“‘*`[") or bool(after and after in "\"'»”’*`]")
                url_ctx = bool(before and before in "/.@#") or bool(
                    after in ("/", "@") or re.match(r"\.[a-zA-Z]{2,}", tail[tm.end():])
                )
                candidates.append((tok, pos, quoted, url_ctx))
                low = _strip_accents(tok.lower())
                if low not in STOPWORDS:
                    pos += 1
                # On s'arrête au premier mot qui a l'air d'un code.
                if low not in STOPWORDS and (any(c.isdigit() for c in tok) or tok.isupper()):
                    break

        # Codes "sans déclencheur" : ABC20 sur une ligne avec un % et un lien.
        if not candidates and re.search(r"%", line) and URL_RE.search(line):
            for tm in re.finditer(r"(?<![\w/.@#-])([A-Z][A-Z0-9]{2,15}\d{1,3})(?![\w.])", line):
                candidates.append((tm.group(1), 3, False, False))

        if not candidates:
            continue
        creator_line = bool(CREATOR_CODE_RE.search(line)) and not re.search(r"%|€", line)

        for tok, pos, quoted, url_ctx in candidates:
            score, reasons = _score_token(
                tok, position=pos, quoted=quoted, line=line, channel_norm=channel_norm, after_url=url_ctx
            )
            if pos == 3:
                score += 1
                reasons.append("format code (sans déclencheur)")
            if creator_line:
                score -= 4
                reasons.append("code créateur (pas une réduc)")

            # Marque + lien : ligne courante puis voisines.
            brand, link = _find_brand(lines, i, bb, resolve_url, channel_norm, title_brand)
            if brand:
                score += 1
                reasons.append(f"marque: {brand.name}")
            else:
                score -= 2
                reasons.append("pas de marque")
            if title_brand and _norm(tok) in (_norm(title_brand.name), _norm(title_brand.name.split()[0])):
                score -= 5
                reasons.append("= marque du titre")
            elif brand and _norm(tok) == _norm(brand.name):
                score -= 5  # "code NORDVPN" est souvent le nom de la marque, pas le code
                reasons.append("= nom de marque")

            if score < min_score:
                continue

            discount = None
            for ctx in _neighbors(lines, i):
                discount = find_discount(ctx)
                if discount:
                    break
            if not brand and not discount:
                continue  # ni marque ni réduction : inutilisable (codes de jeux, etc.)

            key = tok.upper()
            prev = found.get(key)
            if prev is None or score > prev.score:
                found[key] = PromoCode(
                    code=tok,
                    brand=brand.name if brand else None,
                    brand_domain=brand.domain if brand else None,
                    category=(brand.category if brand and brand.category != "Autre" else None)
                    or guess_category(" ".join(_neighbors(lines, i)) + " " + title + " " + (brand.name if brand else "")),
                    discount=discount,
                    link=link,
                    score=score,
                    context=line[:200],
                    reasons=reasons,
                )
    return sorted(found.values(), key=lambda p: -p.score)


if __name__ == "__main__":  # petit test manuel : python -m collector.extract < description.txt
    import sys

    for p in extract_codes(sys.stdin.read(), channel=sys.argv[1] if len(sys.argv) > 1 else ""):
        print(json.dumps(p.to_dict(), ensure_ascii=False))
