# Codes promo des youtubeurs

Site qui lit les descriptions des vidéos YouTube, en extrait les codes promo
des influenceurs et les rend cherchables. **100 % gratuit** : pas d'IA, pas d'API payante.

## Comment ça marche
1. `collector/fetch.py` récupère les vidéos récentes :
   - des chaînes listées dans `collector/config.json` (flux RSS public de YouTube),
   - d'une recherche par mots-clés (`"code promo"`, `"avec le code"`…) via yt-dlp.
2. `collector/extract.py` trouve les codes : regex + score (proximité de « code »,
   majuscules/chiffres, %/€ sur la ligne, nom de la chaîne dans le code…). La marque
   vient du lien le plus proche (les liens raccourcis bit.ly & co sont suivis), du
   dictionnaire `collector/brands.json`, du titre de la vidéo ou du texte.
   Codes créateur Fortnite, QR codes, « code source », sites de paris… sont exclus.
3. `collector/merge.py` fusionne avec la base `site/data/codes.json` et retire les codes
   non revus depuis 180 jours.
4. `site/` est un site statique (HTML/CSS/JS, recherche floue maison, sans librairie).
5. `.github/workflows/collect.yml` relance tout chaque jour et publie sur GitHub Pages.

## En local
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest                      # tests de l'extracteur
.venv/bin/python -m collector         # collecte (--no-search / --no-channels / --max-search 30)
python3 -m http.server -d site 8000   # puis http://localhost:8000
```

## Mise en ligne (GitHub Pages)
1. Crée un dépôt GitHub et pousse ce dossier sur la branche `main`.
2. Settings → Pages → Source : **GitHub Actions**.
3. Actions → « Collecte des codes promo » → **Run workflow**.
4. (Facultatif) Si YouTube bloque yt-dlp depuis GitHub, crée une clé **gratuite**
   YouTube Data API v3 sur console.cloud.google.com et ajoute-la en secret `YOUTUBE_API_KEY`.

## Régler
- Ajouter des youtubeurs / recherches : `collector/config.json`.
- Ajouter des marques (nom + catégorie) : `collector/brands.json`.
- Trop de faux positifs : monter `min_score` dans la config ; pas assez : le baisser.
