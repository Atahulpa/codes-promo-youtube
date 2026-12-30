"""Extraction des codes promo depuis une description YouTube.

100 % local, sans IA ni API : des regex trouvent des candidats, puis un
score (proximité d'un déclencheur, forme du code, contexte de la ligne,
nom de la chaîne...) décide lesquels sont de vrais codes. La marque est
déduite du lien le plus proche, du dictionnaire brands.json ou du texte.

Extracts promo codes from a YouTube description.

100 % local, without AI or API: regular expressions find candidates, then a score (distance to a trigger
word, shape of the code, context of the line, name of the channel...) decides which ones are real codes. The
brand is deduced from the nearest link, from the brands.json dictionary or from the text.

Path of a description: extract_codes() -> _candidates() finds the words after "code" -> _score_token() gives
points -> _contexts() and _find_brand() find the brand -> discount_near(), find_detail(), find_expiry()
complete it.
To test a text by hand: python -m collector.extract "Channel name" < description.txt
After any change to a rule: pytest collector/tests, and add an example to test_extract.py.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, asdict, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

BRANDS_FILE = Path(__file__).with_name("brands.json")

# Seuil par défaut : en dessous, le candidat est jeté.
# Default threshold: below it, the candidate is thrown away. config.json can change it (min_score).
DEFAULT_MIN_SCORE = 6

# Link shorteners: the brand is only known after following the link. To add one, write its domain.
SHORTENERS = {
    "bit.ly", "tinyurl.com", "geni.us", "cutt.ly", "rebrand.ly", "shorturl.at",
    "lnk.to", "smarturl.it", "t.co", "ow.ly", "is.gd", "buff.ly", "tidd.ly",
    "go.magik.ly", "l.instagram.com", "fas.st", "rb.gy", "s.click.aliexpress.com",
    "urlz.fr", "urlr.me", "onelink.me", "app.link", "linktw.in", "shor.by", "mdsh.io", "kit.co", "glnk.io",
    "filify.co", "urls.fr", "prz.io", "lk.gt", "c3po.link", "linkster.co", "urlgeni.us", "bitly.ws", "howl.me", "shopmy.us", "liketk.it", "ltk.app", "amzlink.to", "a.co", "spoo.me", "dub.sh", "short.gy",
    "shrsl.com", "fbrq.com", "myntr.in", "goaff.pro", "refr.cc", "rfrl.co", "amzn.eu", "amzn.to", "snwbl.io", "reurl.cc", "urly.it", "endlss.io", "clnmy.com", "woto.ink", "fany.us", "desen.io", "lfp.yt",
}

# Déclencheurs, du plus long au plus court (l'alternance regex prend le 1er qui matche).
# Trigger words ("code promo", "Rabattcode"...), longest first: the first one that matches is taken. The
# (?<!sans\s) at the start rejects "without code".
# To support another language, add its words here, in DISCOUNT_PATTERNS, STOPWORDS and LANG_WORDS, and a
# market in config.json.
TRIGGER_RE = re.compile(
    r"""(?ix)
    (?<![\w])(?<!sans\s)(?<!no\s)(?<!ohne\s)(?<!sin\s)(?<!senza\s)(?<!sem\s)(?<!bez\s)
    (?:
        codes?\s+(?:de\s+)?(?:promos?|promotion(?:nel)?s?|r[ée]duc(?:tion)?s?|remise|parrainage|exclusif|sp[ée]cial|avantage|partenaire)
      | codes?\s+cr[ée]ateur | creator\s+code
      | (?:promo|discount|coupon|voucher|referral)\s*codes?
      | (?:gutschein|rabatt|aktions|vorteils|korting(?:s)?|actie|promo)[-\s]?codes?                      # de, nl
      | c[óo]digos?\s+(?:de\s+|del\s+)?(?:descuentos?|descontos?|promo(?:cional|cionales|ci[óo]n|[çc][ãa]o)?|cup[óo]n|cupom|invitaci[óo]n|convite|referidos?)   # es, pt
      | c[óo]digos? | cup[óo]n(?:es)? | cupom | cupons | cup[ãa]o
      | codic[ei]\s+(?:di\s+)?(?:sconto|promo(?:zionale)?|coupon|invito|amico|referral)                   # it
      | codic[ei]
      | kod(?:u|em|y)?\s+(?:rabatow\w+|promocyjn\w+|zni[żz]kow\w+|polecaj[ąa]c\w+|zapros\w+)             # pl
      | kod(?:u|em|y)?
      | codes?
      | coupon | voucher
    )
    (?![\w])
    (?:\s+(?:est|is|ist|es|[èe]|é|to|:|=|->|→)(?!\w))?
    """
)

# Un code peut contenir des lettres accentuées (NOËL20).
# A code may contain accented letters (NOËL20).
TOKEN_RE = re.compile(r"[^\W_][\w\-]{1,40}")
URL_RE = re.compile(
    r"(?i)(?<![\w@.])((?:https?://|www\.)[^\s<>\"'()\[\]]+|[a-z0-9-]+(?:\.[a-z0-9-]+)*"
    r"\.(?:com|fr|gg|io|co|eu|net|org|shop|store|app|tv|me|be|ch|de|at|uk|ly|to|ai|news|paris|pro|tech|es|it|pt|br|mx|ar|cl|nl|pl|ca|au|us|ie|club|online|link|xyz|health|fit|life|world)(?![\w.])(?:/[^\s<>\"'()\[\]]*)?)"
)

# Réductions : (motif, mise en forme). Le plus précis d'abord.
# Building blocks of the discounts: "up to", "off", "free", currency, months. {_UPTO} inserts them in the
# patterns below.
_UPTO = r"(?P<upto>jusqu.?\s?[àa]\s+|up\s+to\s+|bis\s+zu\s+|hasta\s+(?:un\s+)?|fino\s+al?\s+|at[ée]\s+|tot\s+(?:wel\s+)?|nawet\s+(?:do\s+)?)?"
_OFF = (r"(?:de\s+|di\s+)?(?:r[ée]duc\w*|remise|off\b|discount|en\s+moins|d'[ée]conomies?|rabatt\b|descuento|dto\b|menos\b|sconto"
        r"|desconto|korting|zni[żz]ki|rabatu|taniej|g[üu]nstiger|sparen)")
_GIFT = r"(?:offerte?s?|gratuits?|de\s+bonus|en\s+cadeau|gratis|geschenkt|guthaben|de\s+regalo|in\s+omaggio|gr[áa]tis|gratis\s+tegoed)"
_CUR = r"€|euros?\b|R\$|\$|£|z[łl]\b|CHF\b"
_MONTHS = r"(?:mois|months?|monate?|meses|mes|mesi|maanden|miesi[ąa]ce|miesi[ęe]cy)"
_FREE = r"(?:offerts?|gratuits?|free|gratis|kostenlos|gr[áa]tis|extra\s+gratis)"
# Discounts: (pattern, kind). Most precise first. `n` is the number, `u` the currency.
DISCOUNT_PATTERNS = [
    (re.compile(rf"(?i){_UPTO}[-–−]?\s?(?P<n>\d{{1,2}})(?:[.,]\d+)?\s?%"), "pct"),
    (re.compile(rf"(?i){_UPTO}(?P<n>\d{{1,4}})\s?(?P<u>{_CUR})\s*{_GIFT}"), "gift"),
    (re.compile(rf"(?i){_UPTO}(?P<u>R\$|[$£€])\s?(?P<n>\d{{1,4}})(?:[.,]00)?\s*{_OFF}"), "off"),
    (re.compile(rf"(?i){_UPTO}(?P<n>\d{{1,4}})\s?(?P<u>{_CUR})\s*{_OFF}"), "off"),
    (re.compile(rf"(?i){_UPTO}(?<![\w.,])[-–−]\s?(?P<n>\d{{1,4}})\s?(?P<u>{_CUR})"), "off"),
    (re.compile(r"(?i)\bsave\s+(?P<u>[$£€])(?P<n>\d{1,4})\b"), "off"),
    (re.compile(rf"(?i)(?P<n>\d{{1,2}})\s+(?:extra\s+)?{_MONTHS}\s+(?:d[’']abonnements?\s+)?(?:suppl[ée]mentaires?\s+|adicionales\s+|extra\s+)?{_FREE}"), "months"),
    (re.compile(rf"(?i)(?P<n>\d{{1,2}})\s+{_MONTHS}\s+(?:d[’']abonnements?\s+)?(?:suppl[ée]mentaires?|en\s+plus|adicionales|extra)\b"), "months"),
    (re.compile(r"(?i)livraison\s+(?:gratuite|offerte)|free\s+shipping|frais\s+de\s+port\s+offerts|(?:kostenlose[rn]?|gratis)\s*versand"
                r"|env[íi]o\s+gratis|spedizione\s+gratuita|frete\s+gr[áa]tis|portes\s+gr[áa]tis|gratis\s+verzending|darmow[aą]\s+dostaw[aę]"), "ship"),
]
# « 3 % par an », « taux de 2 % », « 100 % gratuit » ne sont pas des réductions.
# "3 % per year", "rate of 2 %", "100 % free" are not discounts.
NOT_DISCOUNT_RE = re.compile(r"(?i)^\s*(?:par\s+an|/\s?an|brut|net\b|d'int[ée]r[êe]t|apy|of\s+(?:the|people)|des\s+(?:gens|fran)|natural|cotton|coton|vegan|gratuit|free\b|gratis|jaar|rente|zinsen)")

# Words that make a promo code likely (+2 points).
CONTEXT_POSITIVE_RE = re.compile(
    r"(?i)%|€|\$|£|offert|r[ée]duc|remise|discount|\boff\b|gratuit|free|promo|[ée]conomis|save|bonus|exclusi|sponsor|partenaire|partner|rabatt|spar(?:en|t|st)\b|gutschein|werbung|anzeige|descuento|ahorr|gratis|sconto|risparmi|desconto|economiz|korting|zni[żz]k|rabat|taniej|reklama|\bdto\b"
)
# Creator codes (Fortnite...): they support the YouTuber but give no discount.
CREATOR_CODE_RE = re.compile(r"(?i)cr[ée]ateur|creator|creador|criador|creatore|tw[óo]rcy|fortnite|item\s*shop|boutique\s+d'objets|support[- ]a[- ]creator|tienda\s+de\s+(?:objetos|fortnite)|loja\s+(?:de\s+itens|do\s+fortnite)|sklep\w*\s+fortnite")
# Lines to ignore entirely: QR code, source code, highway code, dress code, game codes to redeem...
NOISE_LINE_RE = re.compile(
    r"(?i)\bqr\s*codes?|codes?\s+source|source\s+code|code\s+(?:de\s+la\s+route|civil|p[ée]nal|du\s+travail|postal|couleur|wifi|morse)"
    r"|\bqr\b.{0,12}(?:code|c[óo]digo|codice|kod)|(?:c[óo]digo|codice|kod)\s*qr|quell?code|c[óo]digo\s+(?:fuente|fonte|penal|postal|civil|de\s+barras|vin|abierto|aberto|secreto)|codice\s+(?:sorgente|fiscale|civile|penale|della\s+strada|a\s+barre|segreto)"
    r"|kod\w*\s+(?:[źz]r[óo]d[łl]ow\w+|pocztow\w+|kreskow\w+|pin)|desaf[íi]os?\s+de\s+c[óo]digo|claude\s+code|vs\s+code|\bcoder\b|\bcoding\b|dress\s*code|vibe\s*cod|licen[cs]e\s+code|code\s+(?:de\s+)?licen[cs]e|code\s+dot\b"
    # Codes de jeux à échanger, codes amis, codes de map : rien à acheter.
    r"|(?:code|codes)\s+(?:map|ami|ile|île|roblox|cadeaux?|gift|triche)\b|map\s+code|friend\s+code|c[óo]digos?\s+(?:de\s+)?(?:amigo|mapa|isla|ilha|roblox|regalos?)|gift\s*codes?|redeem\?code|/redeem\b"
)

# Mots qui ne sont jamais des codes (comparés en minuscules, sans accents).
# Words that are never codes (compared in lowercase, without accents). When an ordinary word shows up as a
# code on the site, add it here.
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
nouveau nouvelle new disponible dispo disponibles available maintenant now aujourd today
profite profitez obtenez obtiens beneficie beneficiez saisis saisissez entrez entre utilise utilisez utiliser rentre rentrez valide validez paiement moment
suivant suivants unique personnel inclus automatiquement appliquer applique applied apply enter then puis pendant durant encore toujours comme sera donne donnant permet
lors faire avoir avez mention ajoute ajoutez profiter compte inscription cadeau cadeaux gift save get-it all-in
vps hosting partenariat partenariats exceptionnel exceptionnels invitation collabs
bei mit dem den der die das und oder fur auf zum zur im am ist sind ihr euch dein deine mein meine meinem einen einem eine rabatt rabattcode gutschein gutscheincode sparen sparst spart bekommt erhaltet gratis kostenlos hier werbung anzeige beschreibung einkauf bestellung erste ersten nur jetzt neukunden
el los las un una unos unas con para por del al mi tu su sus nuestro codigo codigos descuento descuentos cupon cupones promocional gratis envio compra compras primera primer aqui enlace descripcion usa usando utiliza introduce obtener obten consigue tienes tendras adicional extra todo toda tienda web
il lo gli uno di da del della dello dei con per nel nella sul sulla mio tuo nostro codice codici sconto sconti promo gratis spedizione acquisto acquisti primo prima qui descrizione usa usate utilizza ottenere ottieni avere avrete subito esclusivo esclusiva tutto tutti sito
o os um uma do da dos das no na nos nas com seu sua meu minha nosso cupom cupons cupao desconto descontos frete compra compras primeira aqui descricao link usando garanta ganhe ganhar tenha loja todo todos toda
het een van voor met op mijn jouw onze deze code korting kortingscode actiecode gratis verzending bestelling eerste hier beschrijving gebruik krijg krijgt ontvang alles alle bij en
z ze i w we na do od przy kod kodem kodu kody rabatowy rabatowe promocyjny rabat rabatu znizka znizki znizke znizkowy darmowa dostawa zakupy zakupow pierwsze tutaj opis opisie otrzymasz otrzymacie moim moj nasz wszystko caly asortyment sklepie sklep reklama
na none tba tutoriel tutoriels tuto domaine domaines esim esims hebergement vpn formation guide etape avis test
""".split())


WORDS_FILE = Path(__file__).with_name("words.txt")
# Mots ordinaires de 8 langues, relevés dans 60 000 descriptions (écrits en minuscules par au moins 7 chaînes).
# Ordinary words of 8 languages, taken from 60,000 descriptions (written in lowercase by at least 7
# channels).
COMMON = frozenset(WORDS_FILE.read_text(encoding="utf-8").split())


def _strip_accents(s: str) -> str:
    """"Noël" -> "Noel"."""
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


_FANCY_RE = re.compile("[\U0001d400-\U0001d7ff\uff21-\uff5a\uff10-\uff19]")


def plain_letters(s: str) -> str:
    """Lettres décoratives (gras, italique mathématique...) remises en lettres normales.

    Fancy letters (bold, mathematical italics...) turned back into normal letters.
    """
    return _FANCY_RE.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), s)


def _norm(s: str) -> str:
    """Only lowercase letters and digits, to compare names."""
    return re.sub(r"[^a-z0-9]", "", _strip_accents(s.lower()))


@dataclass
class Brand:
    """A brand. `domain` is None when it is only known by its name."""
    name: str
    domain: Optional[str] = None
    category: str = "Autre"


@dataclass
class PromoCode:
    """A code found. `score` and `reasons` explain why it was kept; `context` is its line."""
    code: str
    brand: Optional[str]
    brand_domain: Optional[str]
    category: str
    discount: Optional[str]
    link: Optional[str]
    score: int
    context: str
    detail: Optional[str] = None   # « sur ta première commande », « dès 50€ d'achat »
    expires: Optional[str] = None  # AAAA-MM-JJ
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


_WORD = r"[^\W_][\w'’&.+-]*"
# One to four words at the start of the line, followed by ":", a discount, "avec"...
_HEAD_RE = re.compile(rf"^[^\w]*({_WORD}(?:\s+{_WORD}){{0,3}}?)\s*(?=[:(|=–—➜→]|[-–]?\s?\d{{1,3}}\s?[%€$]|\s-\s|\s(?:avec|with|code)\b|\s{{2}})", re.I)
# Words that are never a brand.
GENERIC = set("produkten produkte rabatten aktionen artikeln warenkorb schatze vorschlagen angebote gesamtbetrag anleitung verwendung hasło haslo handleiding atencao chile argentina colombia peru sasu eurl gouv collabs referral portable trading soft disclosure pix ml mais natal dezembro novembro junho julho maio funcionando exclusivo promocode promocodes invitation chat suisse schweiz deutschland osterreich espana mexico italia brasil portugal nederland polska usa uk rabattcode rabattcodes gutschein gutscheine werbung anzeige descuento descuentos codigo cupon cupom sconto codice korting kortingscode rabat kod reklama tienda loja negozio sklep winkel partner partners sponsors supplements merch gear camera setup kamera ausrustung musik musica muzyka astuce aucun aucune campagne concernant questions question start sacs choose full lumiere machine chargeur refrigerateur robot ambassadeur ancien "
              "wordpress roblox claude chatgpt beaucoup attention important rappel note nb ps produit produits article articles "
              "internet france paris europe cameroun canada belgique black friday noel christmas lien liens link links site sites code codes promo reduction "
              "shop boutique partenaire partenaires sponsor offre offres bon plan bons plans mes mon ma vos votre profitez profite jusqu le la les un une "
              "avec pour sur tout tous toute recevez obtenez obtiens beneficiez economisez utilisez utilise use get save abonnez rejoignez decouvrez decouvre "
              "decouvrir download telecharger telechargez commandez acheter nouveau instagram tiktok youtube twitter discord twitch facebook "
              "video chapitres sommaire infos info contact email mail musique music materiel mise prix livraison frais commande achat "
              "exclusif exclusive special speciale ici here my the your merci thanks reductions valable win windows mac iphone android ps ps5 pc "
              "collaboration commerciale publicite pub ad affiliation affiliate affilie parrainage inscription application appli app "
              "et ou de du des en ou puis option etape step best top gros grosse super ce cette voici mode vetements beaute makeup maquillage".split())


_LEAD_RE = re.compile(r"(?i)^(?:discover|get|try|shop|visit|check\s+out|download|buy|d[ée]couvrez?|essayez|nutze|entdecke|teste|prueba|descubre|prova|scopri|conhe[çc]a|compre|bestel|zam[óo]w|sprawd[źz])\s+(?=[A-Z0-9])")


def clean_name(name: str) -> str:
    """Remove "Discover", "Get"... at the start, and symbols."""
    name = _LEAD_RE.sub("", name.strip())
    name = re.sub(r"[^A-Za-z0-9À-ɏ\s'’&.+:!-]", "", name).strip(" .:-–'’!+_")
    return re.sub(r"\s+", " ", name)


def _brand_from_head(line: str) -> Optional[str]:
    """« TALIKA : -10% avec le code X », « Sihoo FR (-6 % ...) » : la marque ouvre la ligne.

    "TALIKA : -10% avec le code X", "Sihoo FR (-6 % ...)": the brand opens the line.
    Returns None as soon as the name looks like an ordinary word.
    """
    m = _HEAD_RE.match(line)
    if not m:
        return None
    name = clean_name(m.group(1))
    words = [w for w in re.split(r"[\s'’-]+", _strip_accents(name.lower())) if w]
    if re.match(r"[A-Z]{1,3}\d", name):  # référence de produit (OT05), pas une marque
        return None
    if not words or len(_norm(name)) < 3 or not (name[0].isupper() or name[0].isdigit()) or name[0].isdigit() and len(words) > 1:
        return None
    if not re.search(r"[^\W\d_]", name):  # « 25 »
        return None
    if len(words) == 1 and words[0] in COMMON:  # « Invitation : », « Chat : » : un mot, pas une marque
        return None
    if any(w in GENERIC or w in STOPWORDS for w in words) or _norm(name).isdigit() or len(name) > 32:
        return None
    if name.isupper() and len(name) > 5:
        name = name.title()
    return name


def split_words(label: str) -> list[str]:
    """« simplyseattle » -> simply + seattle, seulement si tout le nom est fait de mots connus.

    "simplyseattle" -> simply + seattle, only if the whole name is made of known words.
    """
    if label in COMMON or len(label) < 8:
        return [label]
    for size in range(len(label) - 4, 3, -1):
        if label[:size] in COMMON and label[size:] in COMMON:
            return [label[:size], label[size:]]
    return [label]


class BrandBook:
    """The brand dictionary (brands.json): domain -> name, category, other spellings (aliases)."""
    def __init__(self, path: Path = BRANDS_FILE):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.by_domain: dict[str, dict] = data["brands"]
        self.ignored = set(data.get("ignored_domains", []))
        self.not_brands = {re.sub(r"[^a-z0-9]", "", w.lower()) for w in data.get("not_brands", [])}
        self.aliases: list[tuple[re.Pattern, str]] = []
        for domain, info in self.by_domain.items():
            for alias in info.get("aliases", []):
                pat = re.compile(r"(?i)(?<![\w])" + re.escape(alias) + r"(?![\w])")
                self.aliases.append((pat, domain))
        self.names = {_norm(a) for info in self.by_domain.values() for a in [info["name"], *info.get("aliases", [])]}
        # Alias les plus longs d'abord ("holy energy" avant "holy").
        # Longest aliases first ("holy energy" before "holy").
        self.aliases.sort(key=lambda x: -len(x[0].pattern))

    @staticmethod
    def domain_of(url: str) -> Optional[str]:
        """Domain of an address, without www."""
        if not re.match(r"(?i)https?://", url):
            url = "http://" + url
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            return None
        return host[4:] if host.startswith("www.") else host or None

    def make(self, domain: str) -> Brand:
        """Brand of a domain that is in the dictionary."""
        info = self.by_domain[domain]
        return Brand(info["name"], domain, info.get("category", "Autre"))

    def _lookup(self, host: str) -> Optional[str]:
        """Known domain that matches, also for a subdomain (fr.shein.com -> shein.com)."""
        parts = host.split(".")
        for i in range(len(parts) - 1):  # fr.shein.com -> shein.com
            cand = ".".join(parts[i:])
            if cand in self.by_domain:
                return cand
        return None

    def is_ignored(self, host: str) -> bool:
        """Social networks and platforms: never the brand."""
        parts = host.split(".")
        return any(".".join(parts[i:]) in self.ignored for i in range(len(parts) - 1))

    def from_domain(self, host: str) -> Optional[Brand]:
        """Known brand or, for an unknown domain, a readable name deduced from it. None for short links and
        social networks.
        """
        known = self._lookup(host)
        if known:
            return self.make(known)
        if self.is_ignored(host) or any(host == s or host.endswith("." + s) for s in SHORTENERS):
            return None
        # Domaine inconnu : on déduit un nom lisible (go.holy-energy.com -> Holy Energy).
        parts = host.split(".")
        label = parts[-2] if len(parts) >= 2 else parts[0]
        if len(parts) >= 3 and parts[-2] in {"co", "com"}:  # xxx.co.uk
            label = parts[-3]
        name = " ".join(w.capitalize() for part in re.split(r"[-_]", label) if part for w in split_words(part))
        registrable = ".".join(parts[-2:])
        return Brand(name, registrable, "Autre")

    def from_text(self, text: str) -> Optional[Brand]:
        """First brand of the dictionary written in this text."""
        for pat, domain in self.aliases:
            if pat.search(text):
                return self.make(domain)
        return None


_BRANDBOOK: Optional[BrandBook] = None


def brandbook() -> BrandBook:
    """The dictionary, read only once."""
    global _BRANDBOOK
    if _BRANDBOOK is None:
        _BRANDBOOK = BrandBook()
    return _BRANDBOOK


def _clean_url(u: str) -> str:
    """Remove the punctuation stuck at the end of an address."""
    return u.rstrip(".,;:!?)»”’'\"")


def find_discounts(text: str) -> list[tuple[int, int, str]]:
    """Toutes les réductions d'une ligne : (début, fin, libellé), dans l'ordre.

    All the discounts of a line: (start, end, label), in order.
    """
    out: list[tuple[int, int, str]] = []
    for pat, kind in DISCOUNT_PATTERNS:
        for m in pat.finditer(text):
            # This piece of text has already been read by a more precise pattern.
            if any(m.start() < e and s < m.end() for s, e, _ in out):
                continue
            g = m.groupdict()
            n = int(g["n"]) if g.get("n") else 0
            unit = g.get("u") or ""
            unit = "€" if unit.lower().startswith(("€", "euro")) else {"zl": "zł", "r$": "R$"}.get(unit.lower(), unit)
            if kind == "pct":
                if not 1 <= n <= 95 or NOT_DISCOUNT_RE.search(text[m.end():]):
                    continue
                label = f"-{n}%"
            elif kind == "off":
                label = f"-{n}{unit}"
            elif kind == "gift":
                label = f"{n}{unit} offerts"
            elif kind == "months":
                label = f"{n} mois offert" + ("s" if n > 1 else "")
            else:
                label = "Livraison offerte"
            if kind != "ship" and n == 0:
                continue
            if g.get("upto"):
                label = "Jusqu'à " + label
            out.append((m.start(), m.end(), label))
    return sorted(out)


def find_discount(text: str) -> Optional[str]:
    """Only the first one, or None."""
    found = find_discounts(text)
    return found[0][2] if found else None


# Ce qui relie un code à la réduction qui le suit : « CODE pour -10% », « CODE : -10% », « CODE (-10%) ».
# What links a code to the discount that follows: "CODE pour -10%", "CODE : -10%", "CODE (-10%)".
_LINK_AFTER_RE = re.compile(
    r"(?i)^[\s\"'»”’*`)\]]*(?:pour|for|to\s+get|f[üu]r|para|por|per|voor|na|spart\s+ihr|sparst\s+du|=|:|->|→|➜|➡️?|\(|\||[-–—]|,)?\s*(?:avoir|obtenir|obtener|avere|ter|b[ée]n[ée]ficier\s+de|profiter\s+de|an?|get|save|une?|les?|vos|tes|einen?|un|uno|il|lo|el|o|a)?\s*(?:extra\s+)?$"
)


def discount_near(line: str, start: int, end: int) -> Optional[str]:
    """Réduction qui va avec le code situé en line[start:end].

    « -5€ avec JDG5 et -10% avec JDG » : chaque code doit garder la sienne.

    Discount that goes with the code at line[start:end].

    "-5€ avec JDG5 et -10% avec JDG": each code must keep its own.
    Order: the one right after the code, then the one before, then any other.
    """
    found = find_discounts(line)

    def joined(items: list[tuple[int, int, str]]) -> str:  # « -70% + 3 mois offerts »
        """"-70% + 3 months free": two discounts that add up."""
        parts = [items[0]]
        for d in items[1:]:
            if len(parts) == 2 or ("%" in d[2] and "%" in parts[-1][2]) or not re.fullmatch(r"(?i)\s*(?:\+|&|et|and|,)\s*", line[parts[-1][1]:d[0]]):
                break
            parts.append(d)
        return " + ".join(d[2] for d in parts)

    after = [d for d in found if d[0] >= end]
    if after and _LINK_AFTER_RE.search(line[end:after[0][0]]):
        return joined(after)
    before = [d for d in found if d[1] <= start]
    if len(before) >= 2:
        pair = joined(before[-2:])
        return pair if " + " in pair else before[-1][2]
    if before:
        return before[0][2]
    return joined(after) if after else None


# ---------------------------------------------------------------- conditions et date de fin

# Conditions, in three steps: where the sentence starts, where it stops, and a word it must contain to be
# useful.
_DETAIL_RE = re.compile(
    r"(?i)^[\s\"'»”*)]*(?:de\s+(?:r[ée]duc\w*|remise|descuento|desconto)|r[ée]duc\w*|rabatt|di\s+sconto|korting|zni[żz]ki|rabatu|off|discount|offerte?s?|gratis)?[\s*]*"
    r"(?P<d>(?:suppl[ée]mentaires?\s+)?(?:sur|d[èe]s|[àa]\s+partir\s+d|pour\s+(?:toute?|ta|ton|votre|une?|les?)|on|your|the\s+entire|when|orders?|auf|f[üu]r\s+(?:deine|eure|alle)|ab|en\s+(?:tu|toda|todo|tus|la|el)|sobre|sul(?:la|l)?|su|na|no|em|op|bij|od|przy)\b[^.;:!?|()\n👉➡→⬇🔗]{4,90})"
)
_DETAIL_STOP_RE = re.compile(
    r"(?i)\s*(?:[,–—-]\s|\+|\b(?:avec|gr[âa]ce|en\s+utilisant|en\s+cliquant|via|ici|here|with|using|by\s+using|when\s+you\s+use|if\s+you|use|mit|[üu]ber|con\s+(?:el|mi|il)|usando|utilizando|com\s+o|met|z\s+(?:moim\s+)?kodem|jusqu|valable|until|and|et\s+(?:de|la|une?|les)|und|y|e|en)\b|https?:|www\.|\bcode\b).*$"
)
_DETAIL_KEY_RE = re.compile(
    r"(?i)\b(?:site|sites?wide|boutique|commandes?|achats?|panier|abonnements?|premi[èe]re?s?|tout|toute|tous|toutes|produits?|articles?|collection|formules?|plans?|orders?|purchases?|"
    r"subscriptions?|first|everything|entire|store|membership|month|bestellung\w*|einkauf\w*|sortiment|alles?|gesamte\w*|shop|pedidos?|compras?|todos?|todas?|tienda|web|ordin[ei]|acquist[oi]|"
    r"tutt[oi]|loja|bestelling|zakupy|zam[óo]wieni\w*|asortyment|wszystko|ca[łl]\w*)\b|\d\s?(?:€|\$|£|z[łl])"
)


def find_detail(line: str, code_at: int) -> Optional[str]:
    """La condition écrite juste après la réduction : « sur tout le site », « dès 50€ d'achat ».

    The condition written right after the discount: "sur tout le site", "dès 50€ d'achat".
    """
    found = sorted(find_discounts(line), key=lambda d: abs(d[0] - code_at))
    for _, end, _ in found[:2]:
        m = _DETAIL_RE.match(line[end:])
        if not m:
            continue
        text = re.sub(r"(?i)\s*(?:\b(?:at|on|in|chez|bei|su|en|na|bij)\s+)?https?\b.*$", "", URL_RE.sub("", m.group("d")))
        first, rest = text.split(" ", 1) if " " in text else (text, "")
        text = (first + " " + _DETAIL_STOP_RE.sub("", rest)).strip(" *_\"'«»“”,-–—&/")
        text = re.sub(r"\s+", " ", re.sub(r"[^\w\s'’€$£%&/.,+-]", "", text)).strip()
        if 8 <= len(text) <= 70 and _DETAIL_KEY_RE.search(text):
            return text
    return None


_MONTHS_BY_NAME = {name: i + 1 for i, names in enumerate((
    "janvier january januar enero gennaio janeiro januari stycznia jan janv", "février fevrier february februar febrero febbraio fevereiro februari lutego feb fév",
    "mars march märz marz marzo março marco maart marca mar", "avril april abril aprile kwietnia avr apr", "mai may mayo maggio maio mei maja",
    "juin june juni junio giugno junho czerwca jun", "juillet july juli julio luglio julho lipca jul juil", "août aout august agosto augustus sierpnia aug",
    "septembre september septiembre settembre setembro września wrzesnia sep sept", "octobre october oktober octubre ottobre outubro października pazdziernika oct okt",
    "novembre november noviembre novembro listopada nov", "décembre decembre december dezember diciembre dicembre dezembro grudnia dec déc dez")) for name in names.split()}
_UNTIL = (r"(?:jusqu.?\s?au|valable\s+(?:jusqu.?\s?)?au|expire\s+le|avant\s+le|(?:valid\s+)?(?:until|through|thru)|ends?(?:\s+on)?|expires?(?:\s+on)?|bis(?:\s+zum)?|hasta(?:\s+el)?|v[áa]lido\s+(?:hasta|at[ée])"
          r"|fino\s+al|entro\s+il|at[ée](?:\s+o\s+dia)?|t/m|tot(?:\s+en\s+met)?|(?:wa[żz]n[ye]\s+)?do)")
# Accepted forms: "until 31/12", "31/12/2026", "31 December", "December 31, 2026".
_EXPIRY_RE = re.compile(
    rf"(?i)(?<!\w){_UNTIL}\s+(?:le\s+)?(?:[^\W\d_]{{4,10}}\s+)?(?:(?P<d>\d{{1,2}})(?:er|st|nd|rd|th|º|\.)?(?:(?P<sep>[/.-])(?P<m>\d{{1,2}})(?:(?P=sep)(?P<y>\d{{4}}|\d{{2}}))?(?!\d)|\s+(?:de\s+)?(?P<mn>[^\W\d_]{{3,12}})\.?(?:\s+(?:de\s+)?(?P<y2>20\d\d))?)"
    rf"|(?P<mn2>[^\W\d_]{{3,12}})\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(?P<y3>20\d\d))?)"
)


def find_expiry(text: str, published: str, lang: str = "") -> Optional[str]:
    """Date de fin annoncée (« jusqu'au 31/12/2026 », « bis zum 5. Januar ») ou None.

    Announced end date ("jusqu'au 31/12/2026", "bis zum 5. Januar") or None.
    Without a year, the next possible date after the video is chosen. An end too far away is ignored.
    """
    try:
        start = date.fromisoformat(published[:10])
    except ValueError:
        return None
    for m in _EXPIRY_RE.finditer(text):
        g = m.groupdict()
        day = int(g["d"] or g["d2"])
        if g["m"]:
            month = int(g["m"])
            if lang == "en" and day <= 12 and month != day:
                if month <= 12:
                    # 05/06: 5 June or May 6? We do not guess.
                    continue  # 05/06 : 5 juin ou 6 mai ? On ne devine pas.
                day, month = month, day
        else:
            month = _MONTHS_BY_NAME.get((g["mn"] or g["mn2"]).lower(), 0)
        year = g["y"] or g["y2"] or g["y3"]
        try:
            if year:
                end = date(int(year) + (2000 if len(year) == 2 else 0), month, day)
            else:
                end = date(start.year, month, day)
                end = end if end >= start else date(start.year + 1, month, day)
        except ValueError:
            continue
        if 0 <= (end - start).days <= (500 if year else 120):
            return end.isoformat()
    return None


def _brand_from_words(line: str) -> Optional[Brand]:
    """« chez Holy », « sur Raid », « sponsorisé par Squarespace »...

    "chez Holy", "sur Raid", "sponsorisé par Squarespace"...
    """
    m = re.search(
        r"(?:chez|sur|on|at|avec|by|from|par|bei|bij|presso|su|na|da|no|en|w|merci\s+[àa]|thanks\s+to|sponsoris[ée]e?\s+par|sponsored\s+by|partenaire\s*:?|d[ée]couvr\w*(?:\s+l'offre)?(?:\s+de)?|offre\s+de)(?:\s+|\s+d'|\s+l')"
        r"([A-Z][\w'&.-]{1,30}(?:\s+[A-Z][\w'&-]{1,30}){0,2})",
        line,
    )
    if not m:
        return None
    name = m.group(1).strip(" .,'")
    name = clean_name(name)
    if any(_strip_accents(w.lower()) in STOPWORDS | GENERIC for w in name.split()) or len(_norm(name)) < 3 or "." in name or _norm(name) in COMMON:
        return None
    return Brand(name, None, "Autre")


def _score_token(tok: str, *, position: int, quoted: bool, line: str, channel_norm: str, after_url: bool) -> tuple[int, list[str]]:
    """Points of a candidate: (score, reasons). -99 = certainly not a code.
    To be stricter overall, raise min_score in config.json; to correct one case, change the points here.
    """
    reasons: list[str] = []
    low = _strip_accents(tok.lower())
    if low in STOPWORDS or low.strip("-_") in STOPWORDS:
        return -99, ["mot courant"]
    if tok.isdigit():
        return -99, ["que des chiffres"]
    if re.fullmatch(r"(?i)\d+[-_]?(?:years?|months?|days?|weeks?|hours?|jahre?|monate?|tage?|jours?|mois|d[íi]as?|mes(?:es|i)?|anni|anos|off|er|pack|in-1)", tok):
        return -99, ["durée"]
    if re.fullmatch(r"\d{1,2}[:h]\d{2}", tok) or re.fullmatch(r"\d+(?:%|€)", tok):
        return -99, ["horaire/prix"]
    if re.fullmatch(r"(?i)\d+(?:er|e|[èe]re|[èe]me|nde?|st|th|h|j|go|gb|ans?|mois|x)", tok):
        return -99, ["nombre"]
    if after_url:
        return -99, ["morceau d'URL"]
    if len(tok) < 3:
        return -99, ["trop court"]

    score = 0
    # Close to the trigger word: 4 points for the first word, then 2, then 1.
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
        # "AdGuard", "Saisis": more likely a name or a verb than a code.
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
        score -= 4
    return score, reasons


def _links(ctx: str, bb: "BrandBook", resolve_url) -> list[tuple[str, str]]:
    """Links of a text: (address, domain). Short links are followed if resolve_url is given."""
    out = []
    for um in URL_RE.finditer(ctx):
        url = _clean_url(um.group(1))
        if not url.lower().startswith("http"):
            url = "https://" + url
        host = bb.domain_of(url)
        if not host:
            continue
        if resolve_url and not bb._lookup(host) and _is_shortener(host, url):
            host = bb.domain_of(resolve_url(url)) or host
        out.append((url, host))
    return out


def _is_shortener(host: str, url: str) -> bool:
    """Is it a short link? Known list, or typical shape: very short domain + a single piece of address
    (lfp.yt/sihoo).
    """
    if any(host == s or host.endswith("." + s) for s in SHORTENERS):
        return True
    # Inconnu mais typique : domaine très court + un seul morceau d'adresse (lfp.yt/sihoo).
    path = urlparse(url).path.strip("/")
    return len(host) <= 8 and bool(path) and "/" not in path and len(path) <= 14


def _looks_like_tracker(host: str) -> bool:
    """Domaines d'affiliation illisibles (c2nwa3.net, hostg.xyz...).

    Unreadable affiliate domains (c2nwa3.net, hostg.xyz...).
    """
    label = host.split(".")[-2] if "." in host else host
    return bool(re.search(r"\d{2}", label)) or host.endswith((".xyz", ".link", ".click")) or len(label) <= 3


def pretty_name(brand: Brand, text: str) -> Brand:
    """« wearejolies.com » -> « We Are Jolies » si la marque est écrite ainsi dans le texte.

    "wearejolies.com" -> "We Are Jolies" if the brand is written that way in the text.
    """
    if not brand.domain:
        return brand
    target = _norm(brand.name)
    words = [w for w in re.findall(r"[^\s,;:!?()\[\]\"«»|*]+", URL_RE.sub(" ", text)) if w[0] not in "@#"]
    for i in range(len(words)):
        joined = ""
        for j in range(i, min(i + 4, len(words))):
            joined += _norm(words[j])
            if joined == target and _norm(words[i]):
                name = clean_name(" ".join(words[i:j + 1]))
                if name.isupper() and len(name) > 5:
                    name = name.title()
                elif name.islower():
                    name = name.title() if " " in name else name.capitalize()
                return Brand(name, brand.domain, brand.category)
            if not target.startswith(joined):
                break
    return brand


def _find_brand(ctxs: list[str], bb: "BrandBook", resolve_url, channel_norm: str = "", title_brand: Optional[Brand] = None):
    """Ordre de confiance : domaine connu > nom de marque connu dans le texte >
    marque du titre > domaine inconnu lisible > nom propre après « chez/sur/par... ».

    Order of trust: known domain > known brand name in the text > brand of the title > readable unknown
    domain > proper noun after "chez / sur / par...".
    Returns (brand, link).
    """
    unknown: Optional[tuple[Brand, str]] = None
    for ctx in ctxs:
        links = _links(ctx, bb, resolve_url)
        for url, host in links:
            known = bb._lookup(host)
            if known:
                return bb.make(known), url
            # La marque est parfois cachée dans le lien (n26-eu.tracker.net)
            b = None if bb.is_ignored(host) and host not in SHORTENERS and "/" not in url[8:] else bb.from_text(re.sub(r"[-./_?=&]", " ", url))
            if b:
                return b, url
            label = _norm(host.split(".")[-2 if "." in host else 0])
            # Site of the YouTuber, not of a sponsor.
            own_site = len(channel_norm) >= 4 and (channel_norm in _norm(host) or (len(label) >= 4 and label in channel_norm))
            if unknown is None and not own_site and not _looks_like_tracker(host):
                ub = bb.from_domain(host)
                if ub:
                    unknown = (ub, url)
        b = bb.from_text(ctx)
        if b and not (unknown and ctx is not ctxs[0]):
            return b, next((u for u, h in links if not bb.is_ignored(h) or h in SHORTENERS), None)
        if unknown:
            # A readable link close by is better than a name further away.
            break  # un lien lisible tout près vaut mieux qu'un nom plus loin
    head = _brand_from_head(ctxs[0])
    if title_brand:
        return title_brand, (unknown[1] if unknown else None)
    if unknown:
        # Lien loin du code + nom clair en début de ligne : le nom gagne, sans le lien.
        # Link far from the code + clear name at the start of the line: the name wins, without the link.
        same_line = any(u == unknown[1] for u, _ in _links(ctxs[0], bb, resolve_url))
        if not head or same_line or _norm(head)[:4] == _norm(unknown[0].name)[:4]:
            return unknown
    if head:
        near = next((u for u, h in _links(ctxs[0], bb, None) if not bb.is_ignored(h) or h in SHORTENERS), None)
        return Brand(head), near
    for ctx in ctxs[:3]:
        b = _brand_from_words(ctx)
        if b:
            return b, None
    return None, None


TITLE_BRAND_RE = re.compile(
    r"(?i)(?:code\s+promo|promo\s*code|coupon\s+code|code\s+de\s+r[ée]duction|coupon|discount\s+code|rabattcode|gutscheincode|gutschein"
    r"|c[óo]digo\s+(?:de\s+)?(?:descuento|promocional|desconto)|cup[óo]n|cupom(?:\s+de\s+desconto)?|codice\s+(?:sconto|promo)|kortingscode|kod\s+(?:rabatowy|promocyjny))\s+"
    r"(?-i:((?:[A-Z0-9]|[a-z]{1,3}[A-Z])[\w.+&'-]*(?:\s+(?!Code|Promo|Coupon)[A-Z][\w.+&'-]*){0,2}))"
)


TITLE_NOISE = {"gives", "give", "get", "free", "best", "new", "biggest", "exclusive", "deal", "deals", "insane",
               "secret", "huge", "ultimate", "working", "valid", "today", "2025", "2026", "2027", "here", "que",
               "pour", "gratuit", "meilleur", "nouveau", "exclusif", "valide", "aujourd"}


def brand_from_title(title: str) -> Optional[Brand]:
    """« Code promo Orbit Mobile : -20% » -> Orbit Mobile (vidéos dédiées à une marque).

    "Code promo Orbit Mobile : -20%" -> Orbit Mobile (videos dedicated to one brand).
    """
    if not title:
        return None
    bb = brandbook()
    known = bb.from_text(title)
    m = TITLE_BRAND_RE.search(title)
    if not m:
        return None
    name = re.split(r"\s*[(:|\-–—]\s*", m.group(1))[0].strip(" .")
    words = [_strip_accents(w.lower()) for w in name.split()]
    if any(w in TITLE_NOISE for w in words) or all(w in GENERIC or w in STOPWORDS or w in COMMON for w in words):
        return known
    if not re.search(r"[^\W\d_]{2}", name):  # « cupom 35% »
        return known
    if known and _norm(known.name).startswith(_norm(name)[:4]):
        return known
    if len(_norm(name)) < 2 or _strip_accents(name.lower()) in STOPWORDS:
        return None
    return Brand(name, None, "Autre")


def guess_category(near: str, whole: str = "") -> str:
    """Catégorie d'après les mots proches du code, sinon d'après le thème de la vidéo.

    Category from the words near the code, otherwise from the theme of the video.
    """
    def best(text: str, minimum: int) -> str:
        scores = {cat: len({m.group(0).lower() for m in pat.finditer(text)}) for cat, pat in category_patterns()}
        top = sorted(scores.values(), reverse=True)
        if not top or top[0] < minimum or (minimum > 1 and len(top) > 1 and top[0] < 2 * top[1]):
            return "Autre"
        return max(scores, key=scores.get)

    cat = best(URL_RE.sub(" ", near), 1)
    return cat if cat != "Autre" else best(URL_RE.sub(" ", whole), 3)


_CAT_PATTERNS: Optional[list] = None


def category_patterns():
    """Words of each category (category_keywords in brands.json), read only once."""
    global _CAT_PATTERNS
    if _CAT_PATTERNS is None:
        data = json.loads(BRANDS_FILE.read_text(encoding="utf-8"))
        _CAT_PATTERNS = [
            (cat, re.compile(r"(?i)(?<![\w])(?:" + "|".join(kws) + r")(?![\w])"))
            for cat, kws in data.get("category_keywords", {}).items()
        ]
    return _CAT_PATTERNS


# Most frequent small words of each language.
LANG_WORDS = {lang: frozenset(words.split()) for lang, words in {
    "fr": "le la les des est et pour avec dans sur vous je une mon ma mes votre vos ce cette pas qui que du au nous plus tout sont ici chez lien vidéo abonne",
    "en": "the and for with you your this that is are my our of to in on from get here use link follow all more will have be it at",
    "de": "der die das und ist mit für auf euch ihr ich nicht ein eine einen den dem im zum zur auch hier mein meine wir von bei oder werden sind mehr",
    "es": "el la los las y es con para en por que una un mi tu del al más este esta aquí se lo su nos como todo gracias código",
    "it": "il la gli di e è con per che una un mio del della nel sul questo questa qui sono più come non anche le da si video codice",
    "pt": "o a os as e é com para em por que uma um meu seu do da no na mais este esta aqui se não como você nos dos das cupom vídeo",
    "nl": "de het een en is met voor op van je ik niet mijn jullie ook hier deze naar bij wij zijn dit dat meer te aan jouw",
    "pl": "i w z na do jest się to nie że jak dla od po za moje moim oraz tutaj mnie ale czy tego film kanał kodem przy",
}.items()}


def detect_lang(text: str) -> str:
    """« fr », « en », « de »... d'après les petits mots les plus fréquents, « xx » si on ne sait pas.

    "fr", "en", "de"... from the most frequent small words, "xx" when unsure.
    """
    words = re.findall(r"[^\W\d_]+", URL_RE.sub(" ", text).lower())
    scores = {lang: sum(w in known for w in words) for lang, known in LANG_WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= max(3, len(words) * 0.06) else "xx"


def _has_code(line: str) -> bool:
    """Does this line announce a code?"""
    return bool(TRIGGER_RE.search(line)) and not NOISE_LINE_RE.search(line)


def _contexts(lines: list[str], i: int) -> list[str]:
    """La ligne du code puis ses voisines utiles, de la plus sûre à la moins sûre.

    On reste dans le même paragraphe quand c'est possible, et on ignore les lignes
    qui annoncent un autre code : elles parlent d'un autre sponsor.

    The line of the code, then its useful neighbours, from the safest to the least safe.

    We stay in the same paragraph when possible, and ignore the lines that announce another code: they are
    about another sponsor.
    """
    lo, hi = i, i
    while lo > 0 and lines[lo - 1]:
        lo -= 1
    while hi + 1 < len(lines) and lines[hi + 1]:
        hi += 1
    # « lien puis code » ou « code puis lien » : on suit l'ordre utilisé dans le paragraphe.
    first_code = next((j for j in range(lo, hi + 1) if _has_code(lines[j])), i)
    # "Link then code" or "code then link": follow the order used in the paragraph.
    links_first = any(URL_RE.search(lines[j]) for j in range(lo, first_code))
    order = (-1, 1) if links_first else (1, -1)

    out = [lines[i]]
    for side in order:
        for d in (1, 2):
            j = i + side * d
            if not lo <= j <= hi or _has_code(lines[j]):
                break
            out.append(lines[j])
    # Isolated line: just look at the other side of the blank.
    if len(out) == 1:  # ligne isolée : on regarde juste de l'autre côté du blanc
        for side in order:
            j = i + side
            while 0 <= j < len(lines) and abs(j - i) <= 2 and not lines[j]:
                j += side
            if 0 <= j < len(lines) and abs(j - i) <= 2 and j != i and not _has_code(lines[j]):
                out.append(lines[j])
    return out


@dataclass
class _Candidate:
    """A word that may be a code. position: 0 = first word after the trigger; quoted: between quotation marks;
    line: line where the code is; brand: brand announced just before the code.
    """
    token: str
    position: int
    quoted: bool
    in_url: bool
    line: str   # ligne où se trouve le code
    start: int
    end: int
    brand: Optional[str] = None  # marque annoncée juste avant le code


_OPEN, _CLOSE = "\"'«“‘*`[【", "\"'»”’*`]】"
# A second code in the same sentence: "JDG ou JDG5".
_ALSO_RE = re.compile(r"(?i)^[\s\"'»”’*`)\]]*(?:et|ou|and|or|/|\+|&|,)\s*(?:(?:avec\s+)?(?:le\s+)?code\s+)?[\"'«“‘*`\[]?\s*([A-Z0-9À-Þ][A-Z0-9À-Þ_-]{2,20})(?![\w.])")


# "Hansshow -20% : APARTE": brand and discount first, code last.
_SWAP_RE = re.compile(
    r"^\s*([^\W\d][\w.+-]*(?:\s+[^\W\d][\w.+-]*)?)\s*[=:]?\s*(?:de\s+)?[-–]?\s?\d{1,3}\s?[%€$]\s*(?::|avec|=)\s*(?:le\s+code\s*:?\s*)?([A-Z0-9][A-Z0-9_-]{2,20})(?![\w.])"
)


def _is_codelike(tok: str) -> bool:
    """Letters and digits together, or all capitals."""
    return any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok) or tok.isupper()


def _candidates(lines: list[str], i: int) -> list[_Candidate]:
    """Words that may be codes on line i, or on the next one when the line ends with "code :".
    Links are masked (same length) so as not to find false codes in them.
    """
    # Les liens sont masqués (même longueur) pour ne pas y piocher de faux codes.
    masked = [URL_RE.sub(lambda m: " " * len(m.group(0)), lines[j]) if j < len(lines) else "" for j in (i, i + 1)]
    out: list[_Candidate] = []

    def shouting(line: str) -> bool:  # ligne tout en majuscules : elles ne signalent plus un code
        """Line entirely in capitals: they no longer point to a code."""
        letters = [c for c in URL_RE.sub(" ", line) if c.isalpha()]
        return len(letters) > 12 and sum(c.isupper() for c in letters) > .8 * len(letters)

    def is_word(tok: str, src: str, quoted: bool, gap: str, trigger: str) -> bool:
        """Mot ordinaire (« tutoriel », « PARTENARIATS » dans un titre en majuscules), pas un code.

        « avec le code CITRON » reste un code : en majuscules et collé au déclencheur.

        Ordinary word ("tutoriel", "PARTENARIATS" in a title in capitals), not a code.

        "avec le code CITRON" stays a code: in capitals and right after the trigger.
        """
        if quoted or tok.lower() not in COMMON:
            return False
        if not tok.isupper() or shouting(src.replace(tok, "", 1)) or re.search(r"\w", gap):
            return True
        return trigger.isupper() and not gap.strip()  # « CÓDIGO IMPORTANTE »

    def is_stop(tok: str) -> bool:
        """Word of the STOPWORDS list, except a few that are also used as codes (NOEL, BONUS...)."""
        low = _strip_accents(tok.lower())
        return low in STOPWORDS and not (tok.isupper() and len(tok) > 3 and low in {"noel", "bonus", "gift", "special", "profite"})

    for m in TRIGGER_RE.finditer(masked[0]):
        src, base = lines[i], m.end()
        tail = masked[0][base: base + 60]
        # « Code promo Hansshow -20% : APARTE » : la marque d'abord, le vrai code ensuite.
        swap = _SWAP_RE.match(tail)
        if swap and _is_codelike(swap.group(2)) and not is_stop(swap.group(2)):
            hint = _brand_from_head(swap.group(1) + " :")
            out.append(_Candidate(swap.group(2), 0, False, False, src, base + swap.start(2), base + swap.end(2), hint))
            continue
        # The sentence is over: what follows is no longer about the code.
        stop = re.search(r"\w\W*[.!?]\s", tail)
        if stop:  # la phrase est finie : ce qui suit ne concerne plus le code
            tail = tail[: stop.end()]
        if all(is_stop(t.group(0)) for t in TOKEN_RE.finditer(tail)):
            # Code seul sur la ligne suivante : « Code promo : \n SQUEEZIE »
            if i + 1 >= len(lines) or tail.strip(" :!👇⬇️➡️→-").count(" ") > 6:
                continue
            src, base, tail = lines[i + 1], 0, masked[1][:60]
        pos = 0
        for tm in TOKEN_RE.finditer(tail):
            if pos > 2:
                break
            tok = tm.group(0).rstrip("-_")
            before, rest = tail[max(0, tm.start() - 1): tm.start()], tail[tm.end():]
            quoted = bool(before and before in _OPEN and rest[:1] and rest[:1] in _CLOSE)
            in_url = bool(before and before in "/.@#") or rest[:1] in ("/", "@") or bool(re.match(r"\.[a-zA-Z]{2,}", rest))
            cand = _Candidate(tok, pos, quoted, in_url, src, base + tm.start(), base + tm.start() + len(tok))
            if is_stop(tok):
                continue
            same_line = src is lines[i]
            alone = not same_line and tok.isupper() and tok == src.strip(" *\"'")
            if not alone and is_word(tok, src, quoted, tail[:tm.start()] if same_line else "", m.group(0)):
                pos += 1
                continue
            out.append(cand)
            pos += 1
            if _is_codelike(tok) or quoted:
                # « code "JDG" pour 10% et "JDG5" pour 5€ » : on continue tant que ça s'enchaîne.
                end = cand.end
                # "code JDG pour 10% et JDG5 pour 5€": go on as long as codes follow each other.
                while True:
                    rest = src[end:]
                    d = next((x for x in find_discounts(rest) if _LINK_AFTER_RE.search(rest[:x[0]])), None)
                    skip = d[1] if d else 0
                    tail2 = re.sub(r"(?i)^\s*(?:de\s+r[ée]duc\w*|off)", lambda k: " " * len(k.group(0)), rest[skip:])
                    also = _ALSO_RE.match(tail2)
                    if not also or not _is_codelike(also.group(1)) or is_stop(also.group(1)):
                        break
                    st = end + skip + also.start(1)
                    out.append(_Candidate(also.group(1), pos - 1, False, False, src, st, st + len(also.group(1))))
                    end = st + len(also.group(1))
                break

    # Codes « sans déclencheur » : ABC20 sur une ligne avec un % et un lien.
    # Codes "without a trigger": ABC20 on a line with a % and a link.
    if not out and "%" in lines[i] and URL_RE.search(lines[i]):
        for tm in re.finditer(r"(?<![\w/.@#-])([A-Z][A-Z0-9]{2,15}\d{1,3})(?![\w.])", masked[0]):
            out.append(_Candidate(tm.group(1), 3, False, False, lines[i], tm.start(1), tm.end(1)))
    return out


def extract_codes(
    description: str,
    *,
    channel: str = "",
    min_score: int = DEFAULT_MIN_SCORE,
    resolve_url: Optional[Callable[[str], str]] = None,
    title: str = "",
    blocked: Optional[re.Pattern] = None,
    published: str = "",
) -> list[PromoCode]:
    """Codes promo d'une description. `blocked` écarte des thèmes entiers (paris, casino...).

    Promo codes of a description. `blocked` removes whole topics (betting, casino...).
    `resolve_url`: function that follows short links (None = do not follow, faster). `published` is needed
    for the end date.
    """
    if not description or (blocked and blocked.search(title)):
        return []
    title_brand = brand_from_title(title)
    bb = brandbook()
    channel_norm = _norm(channel)
    description = plain_letters(description)
    lines = [l.strip() for l in description.replace("\r", "").split("\n")]
    found: dict[tuple[str, str], PromoCode] = {}
    lang = detect_lang(title + " " + description)

    for i, line in enumerate(lines):
        if not line or NOISE_LINE_RE.search(line):
            continue
        cands = _candidates(lines, i)
        if not cands:
            continue
        ctxs = _contexts(lines, i)
        around = " ".join(ctxs)
        if blocked and blocked.search(around):
            continue
        creator_line = bool(CREATOR_CODE_RE.search(line)) and not re.search(r"%|€", line)
        # Computed only if a candidate is promising, as following links takes time.
        brand_link = None  # calculé seulement si un candidat tient la route

        for c in cands:
            score, reasons = _score_token(
                c.token, position=c.position, quoted=c.quoted, line=line + " " + c.line,
                channel_norm=channel_norm, after_url=c.in_url,
            )
            if re.match(r"(?:\s+[A-ZÀ-Þ&]{2,})+\s*:|\s*:\s*\d{5,}", c.line[c.end:]):
                score -= 5  # « CODE PARRAINAGE COUDRE ET BRODER : 1234 » : c'est un nom
                reasons.append("suivi d'autres mots")
            if c.position == 3:
                score += 1
                reasons.append("format code (sans déclencheur)")
            if creator_line:
                score -= 6
                reasons.append("code créateur (pas une réduc)")
            # Even with all the remaining bonuses, it will not pass.
            if score + 3 < min_score:
                continue  # même avec tous les bonus restants, il ne passera pas

            if brand_link is None:
                brand_link = _find_brand(ctxs, bb, resolve_url, channel_norm, title_brand)
            brand, link = brand_link
            if c.brand and not (brand and brand.domain):
                brand = Brand(c.brand)
            tok_norm = _norm(c.token)
            names = [b.name for b in (title_brand, brand) if b]
            if (tok_norm in bb.names and not c.quoted) or (brand and tok_norm.isalpha() and tok_norm == _norm(brand.name)
                                                           and (brand.domain or title_brand)):
                continue  # « code promo NordVPN » : une marque, pas un code
            # The word found may be the brand itself ("code promo NordVPN").
            if any(tok_norm in (_norm(n), _norm(n.split()[0])) for n in names):
                if brand and brand.domain and brand.domain in bb.by_domain or title_brand:
                    score -= 6  # « code promo NordVPN » : c'est la marque, pas le code
                    reasons.append("= nom de marque")
                elif brand and not brand.domain:
                    brand = None  # le « nom de marque » trouvé dans le texte était le code
            if brand:
                score += 1
                reasons.append(f"marque : {brand.name}")
            else:
                score -= 2
                reasons.append("pas de marque")
            if link and len(tok_norm) >= 4 and tok_norm in _norm(link):
                score += 2
                reasons.append("repris dans le lien")
            if score < min_score:
                continue

            discount = discount_near(c.line, c.start, c.end)
            if not discount:
                discount = next((d for d in map(find_discount, ctxs) if d), None)
            if brand and tok_norm in _norm(brand.name) and brand.domain is None:
                brand = None  # « Reflare.io JOHN10 » : le code a été avalé par le nom
            if not brand:
                # Without a brand, a code is no use to anyone.
                continue  # sans marque, un code ne sert à personne
            if blocked and blocked.search(f"{brand.name} {link or ''}"):
                continue

            if brand.domain not in bb.by_domain:
                brand = pretty_name(brand, title + " " + description)
            category = brand.category if brand.category != "Autre" else guess_category(
                around + " " + brand.name + (" " + title if title_brand else ""), title + " " + description
            )
            key = (c.token.upper(), _norm(brand.name))
            prev = found.get(key)
            # Same code twice in the description: keep the best one.
            if prev is None or score > prev.score:
                found[key] = PromoCode(
                    code=c.token,
                    brand=brand.name,
                    brand_domain=brand.domain,
                    category=category,
                    discount=discount,
                    link=link,
                    score=score,
                    context=line[:200],
                    detail=next((d for d in (find_detail(c.line, c.start), *(find_detail(x, 0) for x in ctxs[:2])) if d), None),
                    expires=find_expiry(" \n ".join([c.line, *ctxs[:2]]), published, lang) if published else None,
                    reasons=reasons,
                )
    return sorted(found.values(), key=lambda p: -p.score)


# ---------------------------------------------------------------- offres sans code (la réduction est dans le lien)

_OFFER_RE = re.compile(
    r"(?i)(?:grosse\s+|super\s+)?(?:r[ée]duction|remise|offre|promo)\s+(?:exclusive|sp[ée]ciale)|exclusive\s+(?:discount|deal|offer)|(?:special|huge)\s+discount"
    r"|exklusive[rn]?\s+(?:rabatt|angebot)|(?:descuento|oferta)\s+exclusiv[oa]|(?:sconto|offerta)\s+esclusiv[oa]|(?:desconto|oferta)\s+exclusiv[oa]"
)
_GIFT_OFFER_RE = re.compile(
    r"(?i)(?P<upto>jusqu.?\s?[àa]\s+)?(?<![\d.,])(?P<n>\d{1,3})\s?€\s+(?:en\s+actions?|de\s+(?:bonus|prime|bienvenue)|en\s+(?:utilisant|ouvrant|vous\s+inscrivant|t'inscrivant))|bon\s+d.achat\s+de\s+(?P<n2>\d{1,3})\s?€")
_SPONSOR_RE = re.compile(
    r"(?i)sponsor|partenaire|partenariat|partner|merci\s+(?:à|a|encore)|soutien|soutenir|soutenu|offre|deal|t[ée]l[ée]chargez?|thanks?\s+to|powered|werbung|anzeige|patrocin|gracias\s+a|obrigad|grazie\s+a|collab|publicit[ée]")
# Often plain links to a product or a book. PARTNER: no benefit written, so nothing is promised (same word
# in site/app.js).
_NOT_SPONSORS = {"Fnac", "Audible", "Sephora", "LDLC", "Decathlon", "Corsair"}  # simples liens vers un produit ou un livre
PARTNER = "Lien partenaire"  # aucun avantage écrit : on ne promet rien


def _personal_link(url: str, channel: str) -> bool:
    """« nordvpn.com/baladementale » : le nom de la chaîne est dans l'adresse.

    "nordvpn.com/baladementale": the name of the channel is in the address.
    """
    parsed = urlparse(url)
    tail = _norm(parsed.path + parsed.query)
    names = [_norm(channel), *(_norm(w) for w in re.split(r"\W+", channel) if len(w) >= 5)]
    return any(len(n) >= 4 and n in tail for n in names)


# Beyond that, it is a list of affiliate links, not partners.
MAX_OFFERS = 6  # au-delà, c'est une liste de liens affiliés, pas des partenaires


def extract_offers(description: str, *, codes: list[PromoCode] = (), title: str = "", resolve_url: Optional[Callable[[str], str]] = None,
                   blocked: Optional[re.Pattern] = None, published: str = "", channel: str = "") -> list[dict]:
    """Réductions données par un simple lien : « 4 mois offerts sur NordVPN : https://nordvpn.com/squeezie ».

    Plus strict que pour les codes : marque du dictionnaire, et lien juste à côté de la réduction. Sans réduction
    écrite, il faut un lien au nom de la chaîne et une phrase de partenariat ; l'offre s'appelle alors « Lien partenaire ».

    Discounts given by a plain link: "4 mois offerts sur NordVPN : https://nordvpn.com/squeezie".

    Stricter than for codes: brand of the dictionary, and link right next to the discount. Without a written
    discount, it takes a link in the name of the channel and a partnership sentence; the offer is then
    called "Lien partenaire".
    """
    if not description or (blocked and blocked.search(title)):
        return []
    bb = brandbook()
    lines = [l.strip() for l in plain_letters(description).replace("\r", "").split("\n")]
    lang = detect_lang(title + " " + description)
    taken = {_norm(c.brand) for c in codes}
    found: dict[str, dict] = {}
    for i, line in enumerate(lines):
        if not line or len(line) > 400 or NOISE_LINE_RE.search(line):
            continue
        amounts = find_discounts(line)
        special = _OFFER_RE.search(line)
        gift = _GIFT_OFFER_RE.search(line)
        partner = not amounts and not special and not gift
        if partner and not URL_RE.search(line):
            continue
        near = [line] + [l for l in lines[i + 1:i + 2] if l and not find_discounts(l)]
        if not URL_RE.search(line) and not (len(near) > 1 and URL_RE.search(near[1])):
            # Link above the line.
            near = [line] + [l for l in lines[max(0, i - 1):i] if l and not find_discounts(l)]  # lien au-dessus
        links = [(u, h) for l in near for u, h in _links(l, bb, resolve_url)]
        if not links or any(_has_code(l) for l in near) or (blocked and blocked.search(" ".join(near))):
            continue
        brand = link = None
        for url, host in links:
            known = bb._lookup(host)
            if known:
                brand, link = bb.make(known), url
                break
        if not brand:
            brand = next((b for b in map(bb.from_text, near) if b), None)
            link = next((u for u, h in links if h in SHORTENERS or _looks_like_tracker(h)), None)
        if not brand or not link or brand.category in ("Généraliste", "Autre") or _norm(brand.name) in taken or not link.startswith("http"):
            continue
        if blocked and blocked.search(brand.name):
            continue
        # An interest rate, not a discount.
        if brand.category == "Banque & finance" and amounts and "%" in amounts[0][2]:
            continue  # un taux d'intérêt, pas une réduction
        if partner and (brand.name in _NOT_SPONSORS or _norm(brand.name) in _norm(channel) or not _personal_link(link, channel)
                        or not _SPONSOR_RE.search(" ".join([line, *lines[max(0, i - 1):i]]))):
            continue
        amount = amounts[0][2] if amounts else None
        if gift and not amount:
            amount = ("Jusqu'à " if gift.group("upto") else "") + f'{gift.group("n") or gift.group("n2")}€ offerts'
        if brand.name in found and (partner or found[brand.name]["discount"] != PARTNER):
            continue
        found.pop(brand.name, None)
        found.setdefault(brand.name, {
            "brand": brand.name, "brand_domain": brand.domain, "category": brand.category, "link": link,
            "discount": amount or ("Réduction exclusive" if special else PARTNER),
            # une somme offerte (banque, bourse) demande presque toujours un dépôt ou un achat : on le dit
            "detail": find_detail(line, 0) or ("sous conditions, à lire sur le site" if amount and (gift or brand.category == "Banque & finance") else None),
            "expires": find_expiry(" ".join(near), published, lang) if published else None,
        })
    return list(found.values()) if len(found) <= MAX_OFFERS else []


if __name__ == "__main__":  # petit test manuel : python -m collector.extract < description.txt
    import sys

    for p in extract_codes(sys.stdin.read(), channel=sys.argv[1] if len(sys.argv) > 1 else ""):
        print(json.dumps(p.to_dict(), ensure_ascii=False))
