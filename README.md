# Codes promo des youtubeurs

**Site : https://atahulpa.github.io/codes-promo-youtube/**

Les youtubeurs donnent des codes promo dans la description de leurs vidéos. Ce projet lit ces
descriptions chaque jour, en extrait les codes et les range sur un site avec une recherche.
Tout est gratuit : ni clé API, ni IA payante, ni serveur.

## Ce que fait le projet

1. **Trouver des vidéos** ([fetch.py](collector/fetch.py)). Trois sources de chaînes :
   - celles que tu suis, dans [config.json](collector/config.json) ;
   - celles que la recherche YouTube (« code promo », « avec le code »…) fait remonter ;
   - celles qui ont déjà donné un code : si elles sont francophones, elles sont relues chaque jour.

   Les vidéos sont lues dans le flux public de chaque chaîne (15 dernières vidéos, description complète).
2. **Extraire les codes** ([extract.py](collector/extract.py)). Chaque mot placé après « code », « coupon »…
   reçoit une note selon sa forme, sa place et ce qui l'entoure. Puis l'algorithme cherche la réduction
   qui va avec *ce* code et la marque (lien, dictionnaire [brands.json](collector/brands.json), titre, début de ligne).
   Sont écartés : codes créateur Fortnite, codes de jeux, QR codes, paris, casino, codes sans marque.
3. **Ranger** ([merge.py](collector/merge.py)). Un code par marque, avec les vidéos qui le citent.
   Les orthographes d'une même marque sont fusionnées. Un code disparaît après 180 jours sans être revu.
4. **Afficher** ([site/](site/)). Page statique sans librairie : recherche qui tolère les fautes, catégories,
   marques, youtubeurs, tri, codes gardés (enregistrés sur l'appareil), mode sombre.
5. **Recommencer chaque matin** ([collect.yml](.github/workflows/collect.yml)). GitHub lance les tests,
   la collecte, puis publie le site.

## Régler

| Je veux… | Où |
|---|---|
| suivre un youtubeur | `channels` dans `collector/config.json` |
| exclure un thème | `blocked_keywords` dans `collector/config.json` |
| corriger le nom ou la catégorie d'une marque | `collector/brands.json` |
| être plus strict sur les codes | monter `min_score` dans `collector/config.json` |

## Lancer sur son ordinateur

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest                          # tests
.venv/bin/python -m collector             # collecte complète (--no-search : sans la recherche, --rescan : tout réanalyser)
python3 -m http.server -d site 8000       # puis http://localhost:8000
```

Lancer une collecte à la main sur GitHub : onglet **Actions** → *Collecte des codes promo* → **Run workflow**.

## Limites

- Personne ne teste les codes : le site montre la date de la vidéo, pas une garantie.
- Les codes montrés à l'écran ou dits à l'oral, sans être écrits dans la description, sont invisibles.
- Une marque inconnue du dictionnaire peut avoir un nom approximatif ou tomber dans « Autre ».
