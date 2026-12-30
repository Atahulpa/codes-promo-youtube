"""Descriptions types (FR/EN) -> codes attendus. Lancer : pytest collector/tests

Typical descriptions -> expected codes. Run with: pytest collector/tests
When the site shows a wrong code, copy its description here first, then correct extract.py until the test
passes.
"""
import pytest

from collector.extract import find_expiry, detect_lang, extract_codes, extract_offers, find_discount


def codes(desc, channel=""):
    """Shortcut: codes of a description."""
    return {p.code.upper(): p for p in extract_codes(desc, channel=channel)}


def test_classic_fr_with_link():
    desc = """Merci à NordVPN de sponsoriser cette vidéo !
👉 -70% + 3 mois offerts avec le code SQUEEZIE sur https://nordvpn.com/squeezie
Mon Instagram : https://instagram.com/squeezie"""
    got = codes(desc, "Squeezie")
    assert "SQUEEZIE" in got
    assert got["SQUEEZIE"].brand == "NordVPN"
    assert got["SQUEEZIE"].discount == "-70% + 3 mois offerts"


def test_code_promo_colon_and_brand_from_domain():
    desc = "Code promo : AMIXEM15 (-15% sur tout le site) ➡️ https://www.holy.gg"
    got = codes(desc, "Amixem")
    assert got["AMIXEM15"].brand == "Holy"
    assert got["AMIXEM15"].category == "Alimentation & boissons"


def test_code_on_next_line():
    desc = "Profitez de 20% de réduction chez Gymshark avec le code :\nLUCAS20\nhttps://gymshark.com"
    got = codes(desc)
    assert "LUCAS20" in got
    assert got["LUCAS20"].brand == "Gymshark"


def test_unknown_domain_becomes_brand():
    desc = "Use code TECH10 for 10% off at https://super-desk-chairs.com/tech"
    got = codes(desc)
    assert got["TECH10"].brand == "Super Desk Chairs"
    assert got["TECH10"].discount == "-10%"


def test_brand_from_alias_without_link():
    desc = "Raid Shadow Legends : utilise le code RAIDFR pour un bonus de bienvenue"
    got = codes(desc)
    assert got["RAIDFR"].brand == "Raid: Shadow Legends"


def test_quoted_lowercase_code():
    desc = "10€ offerts sur votre première commande Deliveroo avec le code « maxime10 »"
    got = codes(desc)
    assert "MAXIME10" in got
    assert got["MAXIME10"].discount == "10€ offerts"


def test_no_trigger_but_code_shape():
    desc = "BLACKFRIDAY25 = -25% sur https://www.razer.com"
    got = codes(desc)
    assert "BLACKFRIDAY25" in got


@pytest.mark.parametrize(
    "desc",
    [
        "Retrouvez le code source sur https://github.com/moi/projet",
        "Scannez le QR code pour rejoindre le Discord",
        "Le code de la route a changé en 2026",
        "Abonne-toi et active la cloche ! https://youtube.com/@moi",
        "Code créateur Fortnite : MICHOU (merci pour le soutien)",
        "Pour plus d'infos, le code est dans la description https://instagram.com/moi",
        "Je vous explique comment j'ai appris à coder en 30 jours",
    ],
)
def test_false_positives(desc):
    assert codes(desc) == {}


def test_brand_name_is_not_the_code():
    desc = "Code NORDVPN pour avoir -60% https://nordvpn.com"
    assert "NORDVPN" not in codes(desc)


def test_multiple_sponsors():
    desc = """SPONSORS
- Surfshark : -82% avec le code INOX sur https://surfshark.com/inox
- Holy : code INOX10 pour -10% https://holy.gg
Mes réseaux : https://twitter.com/inoxtag"""
    got = codes(desc, "Inoxtag")
    assert got["INOX"].brand == "Surfshark"
    assert got["INOX10"].brand == "Holy"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("-20% sur tout", "-20%"),
        ("20 % de réduction", "-20%"),
        ("15€ offerts dès 50€", "15€ offerts"),
        ("3 mois offerts", "3 mois offerts"),
        ("livraison gratuite", "Livraison offerte"),
        ("rien ici", None),
    ],
)
def test_discount(text, expected):
    assert find_discount(text) == expected


def test_code_inside_word_is_not_a_trigger():
    # "Micode" contient "code" : ne doit pas déclencher
    assert codes("Entretiens des auteurs de Micode avec Marc Lassus", "Micode") == {}


def test_known_alias_beats_tracker_domain():
    desc = "➤ Découvrir Hostinger : https://hostg.xyz/SHEB1\nCode promo MICODE pour 10% de réduction"
    got = codes(desc, "Micode")
    assert got["MICODE"].brand == "Hostinger"


def test_creator_code_rejected_even_quoted():
    assert codes('et tu connais, code créateur "michoucroute" dans la boutique Epic Games', "Michou") == {}


def test_title_brand_is_not_a_code():
    got = {p.code: p for p in extract_codes(
        "Code promo eSIM4Travel : -10% avec le code MPF10", title="Code promo eSIM4Travel : -10% sur les eSIM")}
    assert "eSIM4Travel" not in got
    assert got["MPF10"].brand == "eSIM4Travel"


# ------------------------------------------------ cas tirés de vraies descriptions

def test_each_code_keeps_its_own_discount():
    got = codes('Découvrez HOLY https://fr.weareholy.com/JDG - Utilisez mon code "JDG" pour 10% de réduction '
                'et "JDG5" pour 5€ de réduction', "Joueur Du Grenier")
    assert (got["JDG"].discount, got["JDG5"].discount) == ("-10%", "-5€")
    assert got["JDG5"].brand == "Holy"


def test_extra_discount_beats_site_wide_sale():
    got = codes("jusqu’à -50 % sur le site emma.fr et 10 % supplémentaires avec le code INOXTAG", "Inoxtag")
    assert got["INOXTAG"].discount == "-10%"


def test_brand_at_start_of_line():
    assert codes("✴︎ TALIKA : -10% avec le code COLINE10")["COLINE10"].brand == "Talika"
    assert codes("• Zenparko 5€ offerts code 9F8DCD")["9F8DCD"].brand == "Zenparko"


def test_brand_then_discount_then_code():
    got = codes("✅ Code promo YESLAK = -15% avec PAPAENTESLA")
    assert list(got) == ["PAPAENTESLA"]


def test_spelling_of_unknown_brand_comes_from_text():
    got = codes("Merci à Super Desk Chairs !\nCode LEO15 : -15% https://superdeskchairs.com/leo")
    assert got["LEO15"].brand == "Super Desk Chairs"


def test_neighbour_sponsor_does_not_leak():
    got = codes("https://nordvpn.com/leo\n-70% avec le code LEOVPN\nhttps://www.zalando.fr/leo\n-10% avec le code LEOMODE")
    assert (got["LEOVPN"].brand, got["LEOVPN"].discount) == ("NordVPN", "-70%")
    assert (got["LEOMODE"].brand, got["LEOMODE"].discount) == ("Zalando", "-10%")


def test_code_without_brand_is_dropped():
    assert codes("-15% avec le code NATH15") == {}


def test_blocked_topics():
    import re
    desc = "Winamax : 100€ offerts avec le code MOMO10 https://winamax.fr\n\nHoly : -10% code MOMO https://holy.com"
    found = extract_codes(desc, blocked=re.compile(r"(?i)winamax"))
    assert [p.code for p in found] == ["MOMO"]


@pytest.mark.parametrize("text,lang", [
    ("Merci à tous pour vos messages, le lien est dans la description", "fr"),
    ("Thanks for watching, get your discount with the link in the description", "en"),
    ("🎮🔥 12:34", "xx"),
])
def test_language(text, lang):
    assert detect_lang(text) == lang


def test_affiliate_platform_is_not_the_brand():
    got = codes("♡ jusqu’à -85€ sur hellofresh avec le code DESSERT-HFX468 : https://www.filify.co/SHrgN")
    assert got["DESSERT-HFX468"].brand == "HelloFresh"
    assert got["DESSERT-HFX468"].discount == "Jusqu'à -85€"


@pytest.mark.parametrize("text, code, brand, discount", [
    ("Mit meinem Code SIEGISMUND kriegt ihr 10% Rabatt bei Holy", "SIEGISMUND", "Holy", "-10%"),
    ("Usa mi código de descuento MAYA15 en Prozis: 15% de descuento", "MAYA15", "Prozis", "-15%"),
    ("Codice sconto Holafly VIAGGIA5 : 5% di sconto", "VIAGGIA5", "Holafly", "-5%"),
    ("Use o cupom JOYBOY na Growth: https://www.gsuplementos.com.br", "JOYBOY", "Growth Suplementos", None),
    ("Met de code FLOOR20 krijg je 20% korting op https://3bears.nl", "FLOOR20", "3Bears", "-20%"),
    ("Z kodem STALOWY 5% zniżki: https://sklep.kfd.pl", "STALOWY", "KFD", "-5%"),
    ("Use code LEONI10 for 10% off at https://gymshark.com", "LEONI10", "Gymshark", "-10%"),
])
def test_other_languages(text, code, brand, discount):
    got = codes(text)
    assert (got[code].brand, got[code].discount) == (brand, discount)


@pytest.mark.parametrize("text", [
    "MES CODES PROMO PARTENARIATS NORDVPN EMMA HOLY",          # mot ordinaire dans un titre en majuscules
    "Code promo tutoriel : https://www.hostinger.fr",
    "🔑 CÓDIGO IMPORTANTE https://shein.com",
    "Kod promocyjny Yesim https://yesim.app",                   # la marque n'est pas un code
    "Escanea el código QR para Temu https://temu.com",
])
def test_ordinary_words_are_not_codes(text):
    assert codes(text) == {}


def test_uppercase_word_next_to_trigger_is_a_code():
    assert "GARBAGE" in codes("Use code GARBAGE for $5 off https://auraframes.com")


def test_fancy_letters_are_read():
    assert "ILMONDO20" in codes("Usa il codice 𝗜𝗟𝗠𝗢𝗡𝗗𝗢𝟮𝟬 per il 20% di sconto https://www.nuvolazero.it")


def test_glued_domain_is_split():
    assert codes("Code HAWK15 : -15% https://www.healthyhome.com")["HAWK15"].brand == "Healthy Home"


@pytest.mark.parametrize("text, detail", [
    ("-20% sur tout le site avec le code LEO20 https://holy.com", "sur tout le site"),
    ("10€ de réduction dès 50€ d'achat avec le code LEO10 https://holy.com", "dès 50€ d'achat"),
    ("Code LEO10 : 10% off your first order https://holy.com", "your first order"),
    ("Code LEO10 : -10% https://holy.com", None),
])
def test_detail(text, detail):
    assert next(iter(codes(text).values())).detail == detail


@pytest.mark.parametrize("text, lang, end", [
    ("jusqu'au 31/12/2026", "fr", "2026-12-31"), ("valable jusqu'au 5 janvier", "fr", "2027-01-05"),
    ("bis zum 31.12.26", "de", "2026-12-31"), ("until December 31st", "en", "2026-12-31"),
    ("until 05/06/2027", "en", None), ("hasta el 6 de enero", "es", "2027-01-06"), ("jusqu'au 3 mars 2020", "fr", None),
    ("jusqu'au bout", "fr", None),
])
def test_expiry(text, lang, end):
    assert find_expiry(text, "2026-12-20", lang) == end


@pytest.mark.parametrize("text, lang", [
    ("Der Link ist in der Beschreibung und ihr spart mit dem Code", "de"), ("El enlace está en la descripción con mi código para ti", "es"),
    ("Il link è nella descrizione con il codice per te", "it"), ("O link está na descrição com o cupom para você", "pt"),
    ("De link staat in de beschrijving met een code voor jullie", "nl"), ("Link jest w opisie, z kodem macie zniżkę na zakupy", "pl"),
])
def test_eight_languages(text, lang):
    assert detect_lang(text) == lang


def offers(desc, **kw):
    """Shortcut: offers without a code of a description."""
    from collector.extract import extract_offers
    return [(o["brand"], o["discount"]) for o in extract_offers(desc, codes=extract_codes(desc), **kw)]


@pytest.mark.parametrize("text, expected", [
    ("4 mois offerts sur l'abonnement de 2 ans : https://nordvpn.com/neoxi", [("NordVPN", "4 mois offerts")]),
    ("Profitez de 4 mois d'abonnement supplémentaires avec NordVPN\nhttps://nordvpn.com/riadh", [("NordVPN", "4 mois offerts")]),
    ("Réduction exclusive sur NordVPN : https://nordvpn.com/jdg", [("NordVPN", "Réduction exclusive")]),
    ("NordVPN avec le code NEOXI : 4 mois offerts https://nordvpn.com/neoxi", []),        # c'est un code, pas une offre
    ("Mon VPN préféré : https://nordvpn.com/neoxi", []),                                     # aucune réduction écrite
    ("Merci à notre partenaire NordVPN : https://nordvpn.com/leoduff", [("NordVPN", "Lien partenaire")]),
    ("Téléchargez REVOLUT avec ce lien https://get.revolut.com/z4lF/lEOduff", [("Revolut", "Lien partenaire")]),
    ("Merci NordVPN de sponsoriser : https://nordvpn.com/quelquun-dautre", []),               # lien d'une autre chaîne
    ("Jusqu'à 500 € en actions avec Trade Republic → https://trade.re/LeoDuff_dec26", [("Trade Republic", "Jusqu'à 500€ offerts")]),
    ("Un bon d'achat de 13 € RhinoShield : https://url.rhinoshield.fr/LeoDuff", [("RhinoShield", "13€ offerts")]),
    ("Trade Republic : 3 % d'intérêts https://trade.re/LeoDuff", []),
    ("Le PC à -20% sur Amazon : https://amzn.to/abc", []),                                    # simple lien affilié
    ("-20% chez une boutique inconnue https://boutique-inconnue.fr", []),
])
def test_offers_without_code(text, expected):
    assert offers(text, channel="Léo Duff") == expected


def test_gift_says_there_are_conditions():
    o = extract_offers("Revolut : gagnez 20 € en utilisant votre carte https://get.revolut.com/z4lF/inox", channel="Inoxtag")
    assert (o[0]["discount"], o[0]["detail"]) == ("20€ offerts", "sous conditions, à lire sur le site")
