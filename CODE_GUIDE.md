# Code guide

Where to go to change something. Most settings do not need any code: see the table in [README.md](README.md). The English comments are next to the original French ones.

## Path of the data

`collector/__main__.py` runs everything, in this order:

1. `demand.py`: what visitors searched for. `channels.py`: which channels to read.
2. `fetch.py` reads the videos (or `official.py`, with the free YouTube key).
3. `extract.py` finds codes and offers in the descriptions.
4. `merge.py` adds them to `data/codes.json`.
5. `export.py` writes the files of the site, `pages.py` the site in each language, with one page per brand and per YouTuber.

`site/` is the website, `serveur/` the small server that counts searches and votes, `.github/workflows/collect.yml` the daily run.

## I want to change...

| What | Where |
| --- | --- |
| A wrong code shown on the site | add its description to `tests/test_extract.py`, then correct `extract.py` |
| An ordinary word taken for a code | `STOPWORDS` in `extract.py` |
| An ordinary word taken for a brand | `GENERIC` in `extract.py`, or `not_brands` in `brands.json` |
| How strict it is | `min_score` in `config.json`, points in `_score_token()` |
| A new way of writing a discount | `DISCOUNT_PATTERNS` in `extract.py` |
| A sentence of the site | `site/langues/<language>.json` (for French, also `site/index.html`) |
| A new language, codes | the word lists of `extract.py`, then `markets` in `config.json` |
| A new language, site | copy `site/langues/en.json`, then add it to `LANGS` in `site/app.js`, `pages.py` and `outils/pubs.py`, to the two lists of languages in `site/index.html`, and to `.gitignore` |
| Brand descriptions in another language | `collector/about.<language>.json`, like `about.en.json` |
| The ads and the link preview | `ad` in `site/langues/`, then `python3 outils/pubs.py` |
| Order of the codes | `c.rank` in `prepare()`, `site/app.js` |
| What a ticket shows | `ticket()` in `site/app.js`, `FIELDS` in `export.py` |
| Words that lead to a category | `synonyms` in `site/langues/<language>.json` |
| Colours | top of `site/style.css`, `HUES` in `site/app.js` |
| Titles of the pages | `brand_h`, `channel_h`, `cat_h` in `site/langues/<language>.json` |
| Time of the daily run | `cron` in `collect.yml` |

Careful: pushing to `main` publishes the site.

## Check that nothing is broken

    .venv/bin/pytest -q
    node --check site/app.js
    node --test serveur/worker.test.mjs
