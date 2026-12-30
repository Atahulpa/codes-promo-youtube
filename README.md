# Codes promo des youtubeurs

**Site : https://atahulpa.github.io/codes-promo-youtube/**

Les youtubeurs donnent des codes promo dans la description de leurs vidéos. Ce projet lit ces
descriptions chaque jour, en extrait les codes et les range sur un site avec une recherche.
Tout est gratuit : ni clé API, ni IA payante.

## Ce que fait le projet

1. **Trouver des vidéos** ([fetch.py](collector/fetch.py)). Quatre sources de chaînes :
   - celles que tu choisis, dans [config.json](collector/config.json) ;
   - celles que la recherche YouTube fait remonter, dans 8 langues (français, anglais, allemand, espagnol,
     italien, portugais, néerlandais, polonais) ;
   - celles qui ont déjà donné un code et qui ont **au moins 50 000 abonnés ou 3 codes** : relues chaque jour ;
   - celles que les visiteurs du site ont cherchées (voir plus bas).

   Les vidéos sont lues dans le flux public de chaque chaîne (15 dernières vidéos, description complète).
2. **Extraire les codes** ([extract.py](collector/extract.py)). Chaque mot placé après « code », « coupon »…
   reçoit une note selon sa forme, sa place et ce qui l'entoure. Puis l'algorithme cherche la réduction,
   sa condition (« dès 50 € d'achat »), sa date de fin et la marque (lien, dictionnaire
   [brands.json](collector/brands.json), titre, début de ligne). Sont écartés : codes de jeux, QR codes, paris,
   casino, trading, mots ordinaires ([words.txt](collector/words.txt)), codes sans marque.
   Les **offres sans code** (« 4 mois offerts avec mon lien ») sont gardées à part, pour les marques du dictionnaire
   seulement. Si la vidéo n'annonce aucun avantage, le site affiche « Lien partenaire » et ne promet rien.
   Elles ne comptent pas dans le nombre de codes.
3. **Ranger** ([merge.py](collector/merge.py), [channels.py](collector/channels.py)). Un code par marque, avec les
   vidéos qui le citent et le pays du youtubeur. Un code disparaît à sa date de fin, ou après 180 jours sans être revu.
4. **Afficher** ([export.py](collector/export.py), [pages.py](collector/pages.py), [site/](site/)). Site statique sans
   librairie : choix du pays, recherche qui tolère les fautes, une page par marque et par youtubeur, codes gardés
   sur l'appareil, mode sombre. Le site existe en 8 langues : le français à la racine, les autres dans leur
   dossier (`/en/`, `/es/`…), avec les textes de [site/langues/](site/langues/). Les chaînes de moins de 5 000 abonnés ne sont pas montrées (beaucoup de fermes à codes).
5. **Recommencer chaque matin** ([collect.yml](.github/workflows/collect.yml)). GitHub lance les tests,
   la collecte, puis publie le site.

## Ce que cherchent les visiteurs

Le dossier [serveur/](serveur/) contient un petit serveur gratuit (Cloudflare) qui compte les recherches et les copies
de codes, sans rien garder sur les personnes. Chaque matin, la collecte lit cette liste, cherche ces marques et ces
youtubeurs sur YouTube, et les ajoute à `data/demandes.json`. Tant qu'il n'est pas installé, le site marche sans,
et rien n'est envoyé. Installation : [serveur/README.md](serveur/README.md).

## La clé gratuite de YouTube (facultative)

Sans clé, le robot lit les 15 dernières vidéos de chaque chaîne. Avec le secret `YOUTUBE_KEY`
(Settings → Secrets and variables → Actions), [official.py](collector/official.py) ajoute, dans le quota gratuit :

- les vidéos des 6 derniers mois, une fois par chaîne ;
- la vérification quotidienne de toutes les vidéos citées : un code retiré par son youtubeur quitte le site ;
- la recherche et les fiches de chaînes par la voie officielle, à la place de la lecture des pages YouTube.

Si la clé est refusée ou le quota épuisé, la collecte continue avec les flux publics. Ne jamais écrire la clé dans un fichier.

## Régler

| Je veux… | Où |
|---|---|
| suivre un youtubeur | `channels` dans `collector/config.json` |
| exclure un thème | `blocked_keywords` dans `collector/config.json` |
| corriger le nom ou la catégorie d'une marque | `collector/brands.json` |
| écrire ou changer la description d'une marque | `collector/about.json` |
| changer une phrase du site ou une traduction | `site/langues/` (pour le français, aussi `site/index.html`) |
| ajouter une recherche ou un pays | `markets` dans `collector/config.json` |
| changer le nombre d'abonnés demandé | `follow` dans `collector/config.json` |
| être plus strict sur les codes | monter `min_score` dans `collector/config.json` |

## Lancer sur son ordinateur

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest                          # tests
.venv/bin/python -m collector                 # collecte (--no-search : sans recherche, --full-search : toutes les recherches)
.venv/bin/python -m collector --export-only   # refaire les données du site
.venv/bin/python -m collector.pages           # refaire les pages des marques et des youtubeurs
node serveur/essai.mjs                        # puis http://localhost:8791
python3 outils/pubs.py                        # refaire les pubs dans chaque langue (Google Chrome nécessaire)
```

Lancer une collecte à la main sur GitHub : onglet **Actions** → *Collecte des codes promo* → **Run workflow**.

## Limites

- Personne ne teste les codes : le site montre la date de la vidéo, pas une garantie.
- Les codes montrés à l'écran ou dits à l'oral, sans être écrits dans la description, sont invisibles.
- Sans la clé YouTube, seules les 15 dernières vidéos de chaque chaîne sont lisibles : un code plus ancien n'est là que s'il a déjà été relevé.
- Si YouTube demande de ralentir, la collecte s'arrête là et reprend le lendemain.
- Une marque inconnue du dictionnaire peut avoir un nom approximatif ou tomber dans « Autre ».
