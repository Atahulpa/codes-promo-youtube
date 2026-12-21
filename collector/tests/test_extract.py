"""Descriptions types (FR/EN) -> codes attendus. Lancer : pytest collector/tests"""
import pytest

from collector.extract import detect_lang, extract_codes, find_discount


def codes(desc, channel=""):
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
