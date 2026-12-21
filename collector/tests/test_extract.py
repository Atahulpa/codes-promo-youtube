"""Descriptions types (FR/EN) -> codes attendus. Lancer : pytest collector/tests"""
import pytest

from collector.extract import extract_codes, find_discount


def codes(desc, channel=""):
    return {p.code.upper(): p for p in extract_codes(desc, channel=channel)}


def test_classic_fr_with_link():
    desc = """Merci à NordVPN de sponsoriser cette vidéo !
👉 -70% + 3 mois offerts avec le code SQUEEZIE sur https://nordvpn.com/squeezie
Mon Instagram : https://instagram.com/squeezie"""
    got = codes(desc, "Squeezie")
    assert "SQUEEZIE" in got
    assert got["SQUEEZIE"].brand == "NordVPN"
    assert got["SQUEEZIE"].discount == "-70%"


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
