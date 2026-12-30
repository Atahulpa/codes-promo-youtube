"""Chaque langue doit avoir tous les textes, avec les mêmes trous à remplir.

Every language must have all the texts, with the same blanks to fill in.
"""
import json
import re

import pytest

from collector.pages import LANGS, SITE, Language

FR = Language("fr")
HTML = (SITE / "index.html").read_text(encoding="utf-8")
LEGAL = (SITE / "mentions.html").read_text(encoding="utf-8")
JS = (SITE / "app.js").read_text(encoding="utf-8")
blanks = lambda text: set(re.findall(r"\{\w+\}", text if isinstance(text, str) else text[0]))


@pytest.mark.parametrize("code", LANGS)
def test_every_text_exists(code):
    lang = Language(code)
    used = set(re.findall(r'data-t="(\w+)"', HTML)) | {pair.split(":")[1] for group in re.findall(r'data-ta="([^"]+)"', HTML) for pair in group.split(",")}
    used |= set(re.findall(r'\b(?:t|p|rich)\("(\w+)"', JS)) | set(FR.texts)
    if code != "fr":
        used |= set(re.findall(r'data-t="(\w+)"', LEGAL))
    assert used <= set(lang.texts)
    assert all(lang.texts[k] for k in used)
    assert {k: blanks(v) for k, v in FR.texts.items()} == {k: blanks(lang.texts[k]) for k in FR.texts}
    for part in ("when", "categories", "synonyms"):
        assert set(lang.data[part]) == set(FR.data[part])
    forms = {len(v) for v in lang.texts.values() if isinstance(v, list)}
    assert forms == {3 if code == "pl" else 2} and len(lang.months) == 12


def test_french_page_and_french_file_say_the_same():
    clean = lambda s: re.sub(r"\s+", " ", s.replace("&#8288;", "\u2060").replace("&nbsp;", " ").replace("\u00a0", " ")).strip()
    for key, text in re.findall(r'data-t="(\w+)"[^>]*>([^<]*)<', HTML):
        assert clean(text) == clean(FR.texts[key]), key


def test_discounts_are_translated():
    en, pl = Language("en"), Language("pl")
    assert [en.offer(d) for d in ("-20%", "Jusqu'à -20%", "-5€", "20$ offerts", "1 mois offert", "3 mois offerts", "Livraison offerte + -10%")] == \
        ["−20%", "up to −20%", "−€5", "$20 free", "1 month free", "3 months free", "Free shipping + −10%"]
    assert [pl.offer(f"{n} mois offerts") for n in (3, 5, 22)] == ["3 miesiące gratis", "5 miesięcy gratis", "22 miesiące gratis"]
    assert FR.offer("-20%") == "−20\u00a0%" and FR.offer("4 mois offerts") == "4 mois offerts"


def test_app_and_pages_know_the_same_languages():
    assert tuple(json.loads(re.search(r"const LANGS = (\[[^\]]+\])", JS)[1])) == LANGS
