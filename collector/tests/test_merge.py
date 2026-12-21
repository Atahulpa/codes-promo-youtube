from datetime import datetime, timedelta, timezone

from collector.__main__ import remember_channels
from collector.merge import merge


def day(ago):
    return (datetime.now(timezone.utc) - timedelta(days=ago)).date().isoformat()


def pair(code="LEO10", brand="Holy", discount="-10%", ago=1, vid="v1", lang="fr"):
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


def test_only_french_channels_are_remembered():
    assert list(remember_channels({}, [pair()], set(), 10)) == ["UC1"]
    assert remember_channels({}, [pair(lang="en")], set(), 10) == {}
    assert remember_channels({}, [pair()], {"UC1"}, 10) == {}


def test_brand_spellings_are_harmonized():
    out = merge([], [pair(code="AAA1", brand="HOLY DRINK"), pair(code="BBB1", brand="Holy Drink"),
                     pair(code="CCC1", brand="Holy Drink")], 180)
    assert {c["brand"] for c in out} == {"Holy Drink"}
