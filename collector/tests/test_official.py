"""L'API officielle, avec de fausses réponses : aucun de ces tests n'appelle YouTube.

The official API, with fake answers: none of these tests calls YouTube.
"""
import io
import urllib.error
from urllib.parse import parse_qs, urlparse

import pytest

from collector import fetch, official
from collector.channels import country_of
from collector.merge import verify
from collector.official import Api, Refused


def fake(answers, calls=None):
    """Replaces the network: gives the prepared answers and notes the calls."""
    def get(url, key):
        assert key == "cle" and "cle" not in url  # la clé ne doit jamais être dans l'adresse
        what, q = urlparse(url).path.rsplit("/", 1)[1], {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        if calls is not None:
            calls.append((what, q))
        return answers(what, q)
    return get


def item(vid, day, text="…"):
    """One line of a list of videos."""
    return {"snippet": {"title": "T", "channelTitle": "Zed", "description": text}, "contentDetails": {"videoId": vid, "videoPublishedAt": day + "T10:00:00Z"}}


def test_history_stops_at_the_date():
    calls = []
    pages = {"": {"items": [item("a", "2026-12-01"), item("b", "2026-10-01")], "nextPageToken": "p2"},
             "p2": {"items": [item("c", "2026-08-01"), item("d", "2026-05-01")], "nextPageToken": "p3"}}
    api = Api("cle", get=fake(lambda w, q: pages[q.get("pageToken", "")], calls))
    videos = api.history("UCabc", "2026-07-01")
    assert [v["video_id"] for v in videos] == ["a", "b", "c"] and len(calls) == 2 and calls[0][1]["playlistId"] == "UUabc"
    assert fetch.Video(**videos[0]).channel == "Zed"


def test_histories_respects_the_budget():
    api = Api("cle", get=fake(lambda w, q: {"items": [item("v" + q["playlistId"], "2026-12-01")]}))
    videos, done = api.histories([f"UC{i}" for i in range(200)], "2026-07-01", budget=100)
    assert len(done) == len(videos) == 120  # par paquets de 60, puis on s'arrête


def test_quota_refused_stops_everything():
    calls, logs = [], []

    def refuse(what, q):
        raise Refused("403 quotaExceeded")

    api = Api("cle", logs.append, fake(refuse, calls))
    assert api.search("code promo", "FR", "fr") == [] and api.channels(["UC1"]) == {} and api.texts(["v1"]) == {}
    assert api.histories(["UC1"], "2026-07-01", 10) == ([], [])
    assert len(calls) == 1 and len(logs) == 1


def test_errors_never_show_the_key(monkeypatch):
    def broken(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b'{"error":{"errors":[{"reason": "quotaExceeded"}]}}'))

    monkeypatch.setattr(official.urllib.request, "urlopen", broken)
    with pytest.raises(Refused, match="403 quotaExceeded") as e:
        official._get("https://exemple", "SECRET")
    assert "SECRET" not in str(e.value)


def test_channels_and_country():
    c = {"id": "UC1", "snippet": {"title": "Zed", "customUrl": "@zed", "country": "BE", "thumbnails": {"default": {"url": "https://yt3.ggpht.com/abc=s88-c"}}},
         "statistics": {"subscriberCount": "1200"}}
    hidden = {"id": "UC2", "snippet": {"title": "Q", "country": "AE"}, "statistics": {"hiddenSubscriberCount": True}}
    got = Api("cle", get=fake(lambda w, q: {"items": [c, hidden]})).channels(["UC1", "UC2"])
    assert got["UC1"] == {"name": "Zed", "handle": "@zed", "country": "BE", "avatar": "https://yt3.googleusercontent.com/abc", "subs": 1200}
    assert "subs" not in got["UC2"]
    markets = {"fr": {"country": "FR", "countries": ["FR", "BE"]}}
    assert country_of("fr", got["UC1"], markets) == "BE" and country_of("fr", got["UC2"], markets) == "FR"


def test_with_a_key_youtube_pages_are_not_read(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("page YouTube lue alors que l'API est active")

    monkeypatch.setattr(fetch, "http_get", forbidden)
    monkeypatch.setattr(fetch, "_search", forbidden)
    c = {"id": "UC1", "snippet": {"title": "Nota Bene", "customUrl": "@notabene"}, "statistics": {"subscriberCount": "2000000"}}
    answers = {"channels": {"items": [c]}, "search": {"items": [{"snippet": {"channelId": "UC1"}}]}}
    monkeypatch.setattr(fetch, "API", Api("cle", get=fake(lambda w, q: answers[w])))
    assert fetch.resolve_channel_id("@notabene") == fetch.resolve_channel_id("Nota Bene") == "UC1"
    assert fetch.search_channels([("code promo", "FR", "fr")], 30, fetch.SEARCH_FILTERS[:1]) == ["UC1"]
    assert fetch.channel_infos(["UC1"])["UC1"]["subs"] == 2000000


def test_texts_tells_deleted_from_unchecked():
    api = Api("cle", get=fake(lambda w, q: {"items": [{"id": "a", "snippet": {"title": "T", "description": "code ZED10"}}]}))
    assert api.texts(["a", "b"]) == {"a": "T\ncode ZED10", "b": None}
    assert Api("cle", get=fake(lambda w, q: {})).texts(["a"]) == {}  # réponse vide : rien n'est conclu


def entry(code, *videos):
    return {"code": code, "link": "https://x.fr", "first_seen": "2026-08-01", "last_seen": videos[0][1],
            "sources": [{"video_id": v, "published": d} for v, d in videos]}


def test_verify_removes_codes_taken_down():
    codes = [entry("ZED10", ("a", "2026-12-01"), ("b", "2026-10-01")), entry("OLD", ("c", "2026-11-01")), entry("KEEP", ("d", "2026-11-01"))]
    got = verify(codes, {"a": "plus rien", "b": "avec le code zed10", "c": None})
    assert [(c["code"], c["last_seen"], len(c["sources"])) for c in got] == [("ZED10", "2026-10-01", 1), ("KEEP", "2026-11-01", 1)]


def test_verify_does_nothing_when_too_much_would_go():
    codes = [entry(f"C{i}", (f"v{i}", "2026-12-01")) for i in range(100)]
    assert verify(codes, {f"v{i}": "" for i in range(60)}) == codes
