"""Merging, expiry and spelling of brands. Run with: pytest"""
from datetime import datetime, timedelta, timezone

from collector.merge import merge


def day(ago):
    """Date `ago` days ago."""
    return (datetime.now(timezone.utc) - timedelta(days=ago)).date().isoformat()


def pair(code="LEO10", brand="Holy", discount="-10%", ago=1, vid="v1", lang="fr"):
    """A (code, video) pair, as extract_all() returns."""
    return ({"code": code, "brand": brand, "brand_domain": "holy.com", "category": "Autre", "discount": discount,
             "link": None, "score": 9},
            {"video_id": vid, "title": "t", "channel": "Leo", "channel_id": "UC1", "published": day(ago), "lang": lang})


def test_same_code_same_brand_is_one_entry_with_latest_discount():
    out = merge([], [pair(discount="-10%", ago=9, vid="a"), pair(code="leo10", discount="-20%", ago=2, vid="b"),
                     pair(discount="-5%", ago=30, vid="c")], 180)
    assert len(out) == 1
    assert out[0]["discount"] == "-20%" and len(out[0]["sources"]) == 3
    assert (out[0]["first_seen"], out[0]["last_seen"]) == (day(30), day(2))


def test_same_code_other_brand_is_another_entry():
    assert len(merge([], [pair(), pair(brand="Ubigi")], 180)) == 2


def test_rerun_is_stable_and_old_codes_expire():
    once = merge([], [pair()], 180)
    assert merge(once, [pair()], 180) == once
    assert merge([], [pair(ago=200)], 180) == []


def test_brand_spellings_are_harmonized():
    out = merge([], [pair(code="AAA1", brand="HOLY DRINK"), pair(code="BBB1", brand="Holy Drink"),
                     pair(code="CCC1", brand="Holy Drink")], 180)
    assert {c["brand"] for c in out} == {"Holy Drink"}


def test_dictionary_fixes_reach_old_codes():
    import re
    from collector.extract import BrandBook
    from collector.merge import refresh

    def old(brand, domain, code="LEO10", video="v1"):
        return {"id": "x", "code": code, "brand": brand, "brand_domain": domain, "category": "Voyage", "first_seen": "2026-12-01",
                "last_seen": "2026-12-01", "sources": [{"video_id": video, "published": "2026-12-01"}]}

    out = refresh([old("Elgato", "elgato.com"), old("elgato", "elgato.com", video="v2"), old("Shrsl", "shrsl.com"), old("I've", None),
                   old("Casehug", None), old("Petite Marque", "petitemarque.fr")], BrandBook(), re.compile("casehug", re.I))
    assert [(c["brand"], c["category"], len(c["sources"])) for c in out] == [("Elgato", "Tech & gaming", 2), ("Petite Marque", "Voyage", 1)]


def test_offer_is_dropped_when_the_channel_has_a_code():
    from collector.merge import merge_offers
    day = datetime.now(timezone.utc).date().isoformat()
    video = {"video_id": "v", "title": "t", "channel": "Léo", "channel_id": "UC1", "published": day, "lang": "fr"}
    offer = {"brand": "NordVPN", "discount": "4 mois offerts", "link": "https://nordvpn.com/leo"}
    one = merge_offers([], [(offer, video), (offer, video)], [], 180)
    assert len(one) == 1 and "code" not in one[0]
    code = {"brand": "NordVPN", "sources": [{"channel_id": "UC1"}]}
    assert merge_offers(one, [], [code], 180) == []
