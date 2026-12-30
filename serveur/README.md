# Le petit serveur des recherches

Il compte ce que les visiteurs cherchent (mot, pays, jour), les codes copiés et les votes « Ce code marche ? ». Il ne garde ni nom, ni adresse IP,
ni cookie ; les e-mails, numéros et phrases sont jetés. Tout est effacé après 120 jours. L'offre gratuite de
Cloudflare suffit largement.

## Essayer sur son ordinateur, sans compte

```bash
node serveur/essai.mjs
```

Site sur http://localhost:8791, serveur sur http://localhost:8792 (clé de lecture : `essai`).

## Installer (une seule fois)

1. Créer un compte gratuit sur https://dash.cloudflare.com/sign-up
2. Depuis le dossier `serveur/` :

```bash
npx wrangler login
npx wrangler d1 create codes-promo-recherches
```

3. Copier le `database_id` affiché dans `wrangler.toml`, puis :

```bash
npx wrangler d1 execute codes-promo-recherches --remote --file schema.sql
npx wrangler secret put CLE
npx wrangler deploy
```

`CLE` est un long mot de passe inventé : il protège la lecture des recherches.

4. Mettre l'adresse affichée (`https://codes-promo-recherches.….workers.dev`) dans `<meta name="serveur" content="">`
   de `site/index.html`.
5. Sur GitHub, dans *Settings → Secrets and variables → Actions*, ajouter `RECHERCHES_URL` (cette adresse) et
   `RECHERCHES_CLE` (le même mot de passe).
