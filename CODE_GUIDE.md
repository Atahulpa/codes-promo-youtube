# Code guide

Where to go to change something. Most settings do not need any code: see the table in [README.md](README.md). The English comments are next to the original French ones.

## Path of the data

`collector/__main__.py` runs everything, in this order:

1. `demand.py`: what visitors searched for. `channels.py`: which channels to read.
2. `fetch.py` reads the videos (or `official.py`, with the free YouTube key).
3. `extract.py` finds codes and offers in the descriptions.
4. `merge.py` adds them to `data/codes.json`.
5. `export.py` writes the files of the site, `pages.py` one page per brand and per YouTuber.

`site/` is the website, `serveur/` the small server that counts searches and votes, `.github/workflows/collect.yml` the daily run.

## I want to change...

| What | Where |
| --- | --- |
| A wrong code shown on the site | add its description to `tests/test_extract.py`, then correct `extract.py` |
| An ordinary word taken for a code | `STOPWORDS` in `extract.py` |
| An ordinary word taken for a brand | `GENERIC` in `extract.py`, or `not_brands` in `brands.json` |
| How strict it is | `min_score` in `config.json`, points in `_score_token()` |
| A new way of writing a discount | `DISCOUNT_PATTERNS` in `extract.py` |
| A new language | the word lists of `extract.py`, then `markets` in `config.json` |
| Order of the codes | `c.rank` in `prepare()`, `site/app.js` |
| What a ticket shows | `ticket()` in `site/app.js`, `FIELDS` in `export.py` |
| Words that lead to a category | `SYNONYMS` in `site/app.js` |
| Colours | top of `site/style.css`, `HUES` in `site/app.js` |
| Titles of the pages | end of `pages.py` |
| Time of the daily run | `cron` in `collect.yml` |

Careful: pushing to `main` publishes the site.

## Check that nothing is broken

    .venv/bin/pytest -q
    node --check site/app.js
    node --test serveur/worker.test.mjs
