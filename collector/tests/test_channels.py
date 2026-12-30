"""Channels, countries, export and demand. Run with: pytest"""
from collector.channels import country_of, to_follow, to_look_up, update_channels
from collector.demand import confirmed
from collector.export import condition, public_codes, slug

MARKETS = {"fr": {"country": "FR", "countries": ["FR", "BE", "CH"]}, "en": {"country": "US", "countries": ["US", "GB"]},
           "de": {"country": "DE", "countries": ["DE", "CH"]}}
RULE = {"min_subscribers_shown": 5000, "min_subscribers": 50000, "min_codes": 3, "max_channels": 10}
CFG = {"markets": MARKETS, "follow": RULE}


def code(cid="UC1", lang="fr", brand="Holy", **more):
    """Fictitious code. The named values replace the default ones."""
    return {"id": "a" * 10, "code": "LEO10", "brand": brand, "lang": lang, "last_seen": "2026-12-01", "first_seen": "2026-12-01",
            "sources": [{"video_id": "v", "title": "t", "channel": "Léo", "channel_id": cid, "lang": lang, "published": "2026-12-01"}], **more}


def test_country_needs_the_right_language():
    """The country of the channel only counts if people speak the language of the video there."""
    assert country_of("fr", {"country": "Belgium"}, MARKETS) == "BE"
    assert country_of("fr", {"country": "United Arab Emirates"}, MARKETS) == "FR"  # Français à Dubaï
    assert country_of("fr", {"country": "Germany"}, MARKETS) == "FR"
    assert country_of("de", {"country": "Switzerland"}, MARKETS) == "CH"
    assert country_of("en", {}, MARKETS) == "US"
    assert country_of("xx", {"country": "United Kingdom"}, MARKETS) == "GB"


def test_follow_big_channels_or_generous_ones():
    channels = {"gros": {"subs": 900000, "codes": 1}, "genereux": {"subs": 8000, "codes": 5}, "petit": {"subs": 8000, "codes": 1},
                "ferme": {"subs": 40, "codes": 90}, "inconnu": {"codes": 1}, "sans_code": {"subs": 9000000, "codes": 0},
                "demande": {"subs": 9000, "asked": 2}}
    assert set(to_follow(channels, RULE)) == {"gros", "genereux", "inconnu", "demande"}
    assert to_follow(channels, {**RULE, "max_channels": 1}) == ["demande"]


def test_look_up_new_channels_first():
    channels = {"vu": {"codes": 9, "checked": "2026-12-02"}, "vieux": {"codes": 1, "checked": "2026-10-02"},
                "neuf": {"codes": 1}, "neuf5": {"codes": 5}, "rien": {"codes": 0}}
    assert to_look_up(channels, "2026-12-29", 10) == ["neuf5", "neuf", "vieux"]


def test_channels_are_counted_from_codes():
    channels = {"UC9": {"codes": 4, "subs": 10}}
    update_channels(channels, [code(), code(brand="Emma")])
    assert channels["UC1"] == {"codes": 2, "last_code": "2026-12-01", "name": "Léo", "lang": "fr"}
    assert channels["UC9"]["codes"] == 0


def test_site_hides_tiny_channels_and_expired_codes():
    show = lambda c, subs: public_codes([c], {"UC1": {"subs": subs}}, CFG, "2026-12-29")
    assert len(show(code(), 9000)) == 1 and show(code(), 300) == []
    assert len(show(code(), None)) == 1  # abonnés pas encore connus
    assert show(code(expires="2026-12-28"), 9000) == [] and len(show(code(expires="2026-12-29"), 9000)) == 1
    assert public_codes([code()], {"UC1": {"subs": 300}}, {**CFG, "_always": {"UC1"}}, "2026-12-29")


def test_demand_keeps_only_real_names():
    searches = [{"terme": "holy", "pays": "FR", "fois": 3}, {"terme": "leo", "pays": "FR", "fois": 1}, {"terme": "jean dupont", "pays": "FR", "fois": 9}]
    out = confirmed(searches, [code()], {"UC1": {"name": "Léo", "codes": 1}}, {"marques": {"Emma": {"recherches": 5}}})
    assert out == {"marques": {"Emma": {"recherches": 5, "codes": 0}, "Holy": {"recherches": 3, "codes": 1}}, "youtubeurs": {"Léo": {"recherches": 1}}}


def test_slug():
    assert slug("L'Atelier Rose & Flamme") == "l-atelier-rose-flamme" and slug("東京") == ""


def test_conditions_are_recognised_in_every_language():
    assert condition("your first order") == condition("en tu primer pedido") == condition("sul primo acquisto") == condition("sur votre 1ère commande") == "first_order"
    assert condition("on everything") == condition("na cały asortyment") == condition("sur tout le site") == "sitewide"
    assert condition("dès 50€ d'achat") is None and condition("your first Factor box") is None


def test_stops_when_youtube_says_stop(monkeypatch):
    from collector import fetch
    calls = []

    def info(cid):
        calls.append(cid)
        raise fetch.Blocked(cid)

    monkeypatch.setattr(fetch, "channel_info", info)
    monkeypatch.setattr(fetch, "WORKERS", 1)
    assert fetch.channel_infos(["a", "b", "c", "d"]) == {} and calls == ["a"]


def test_reading_channels_stops_when_blocked(monkeypatch):
    from collector import fetch
    calls = []

    def rss(cid):
        calls.append(cid)
        raise fetch.Blocked(cid)

    monkeypatch.setattr(fetch, "fetch_channel_rss", rss)
    monkeypatch.setattr(fetch, "WORKERS", 1)
    assert fetch.fetch_channels(["a", "b", "c"]) == [] and calls == ["a"]


def test_les_votes_comptent_a_partir_de_trois():
    show = lambda v: public_codes([code()], {"UC1": {"subs": 50000}}, CFG, "2026-12-29", None, {code()["id"]: v})[0].get("votes")
    assert show([2, 1]) == [2, 1]
    assert show([1, 1]) is None
