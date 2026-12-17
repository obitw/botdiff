# Installation et déploiement

!!! info "Pas besoin d'héberger le bot pour l'utiliser"
    Pour simplement utiliser BotDiff, [invitez le bot public](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) sur votre serveur. Cette page explique comment faire tourner **votre propre instance**.

## Prérequis

- Docker et Docker Compose ;
- un bot Discord, créé sur le [portail développeur](https://discord.com/developers/applications) :
  - scopes `bot` et `applications.commands` ;
  - permissions `Send Messages`, `Embed Links`, `Attach Files`, `Use Application Commands` ;
  - intent **Message Content** activé (*Bot → Privileged Gateway Intents*), pour les commandes `$`. Sans lui, le bot démarre quand même, mais seules les commandes slash marchent (un message le signale dans les logs) ;
- une clé API Riot ([portail développeur Riot](https://developer.riotgames.com/)).

## Lancer le bot

```bash
git clone git@github.com:obitw/botdiff.git
cd botdiff
cp .env.example .env   # puis renseigner DISCORD_TOKEN et RIOT_API_KEY
docker compose up -d
```

Ensuite, sur le serveur Discord : `/setup_channel` dans le salon des alertes, puis `/add` pour chaque joueur.

## Configuration (`.env`)

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `DISCORD_TOKEN` | | Token du bot Discord |
| `RIOT_API_KEY` | | Clé API Riot |
| `RIOT_PLATFORM` | `euw1` | Serveur de jeu par défaut (`euw1`, `eun1`, `na1`, `kr`…). Le serveur de chaque joueur est détecté automatiquement ; celui-ci ne sert que si Riot ne le donne pas |
| `RIOT_REGION` | déduite | Région de routage des recherches de comptes, déduite du serveur (`euw1` → `europe`) |
| `RIOT_RATE_LIMITS` | `20:1,100:120` | Limites de débit de la clé (`requêtes:secondes`, séparées par des virgules) |
| `MAX_PLAYERS_PER_GUILD` | `25` | Nombre maximum de joueurs suivis sur chaque serveur Discord (`0` : sans limite). Un serveur déjà au-dessus garde ses joueurs, mais ne peut plus en ajouter |
| `BOTDIFF_DATA_DIR` | `/app/data` | Dossier de la base SQLite et du cache (`cache.db`, `cache/images/`) |
| `BOTDIFF_TIMEZONE` | `Europe/Paris` | Fuseau des semaines du classement et de l'heure du récap du lundi |
| `BOTDIFF_FORCE_SYNC` | | `1` pour envoyer les commandes slash à Discord au démarrage même si elles n'ont pas changé (normalement fait seulement quand elles changent) |
| `BACKUP_WEBHOOK` | | URL d'un webhook Discord pour les sauvegardes de la base (facultatif, voir plus bas) |

## Docker

```bash
docker compose logs -f                     # logs
docker compose restart                     # redémarrer
git pull && docker compose up -d --build   # mettre à jour à la main
```

La base SQLite est dans le volume `botdiff_data`. Le bot tourne sous un utilisateur sans droits root et redémarre tout seul s'il plante (`restart: unless-stopped`).

## Sauvegardes de la base

Toute la mémoire du bot est dans un fichier SQLite (`botdiff.db`, volume `botdiff_data`) : joueurs suivis, liaisons Discord, salons, langue, historique du classement, objectifs. Le cache (`cache.db` et `cache/images/`, dans le même volume) n'est pas sauvegardé : il peut être supprimé à tout moment, le bot le reconstruit. Pour ne pas la perdre (volume supprimé, panne du VPS, migration ratée), le bot l'envoie dans un **salon Discord privé** (#saves sur le serveur de dev) :

- **chaque nuit à 4 h**, et **à chaque démarrage** (donc après chaque déploiement) ;
- copie cohérente (API de sauvegarde de SQLite, même pendant que le bot écrit), compressée : `botdiff-AAAA-MM-JJ-HHMM.db.gz` ;
- avec un résumé : joueurs suivis, serveurs, objectifs en cours, parties enregistrées.

Pour l'activer, ajoute dans le `.env` **du VPS** l'URL du webhook du salon, puis redémarre (`docker compose up -d`) :

```
BACKUP_WEBHOOK=https://discord.com/api/webhooks/...
```

⚠️ Cette URL permet à n'importe qui de poster dans le salon : ne la mets jamais dans le dépôt (il est public). Le salon doit rester privé, car la base contient les identifiants Discord des membres et les comptes Riot suivis.

### Suppression automatique

Chaque jour à 5 h, et à chaque démarrage, le bot supprime :

- les **sauvegardes** de plus de 30 jours, dans le salon et dans `/app/data/backups/`. Les 7 plus récentes sont toujours gardées, même vieilles ;
- les données des **serveurs qu'il a quittés** depuis au moins 30 jours. Une réinvitation l'annule, et une panne de Discord ne compte pas comme un départ : le bot redemande confirmation à Discord juste avant de supprimer ;
- les **parties en cache** téléchargées il y a plus de 90 jours.

Le bot retient les sauvegardes qu'il envoie. Celles envoyées par les versions précédentes ne sont retrouvées que s'il peut lire le salon des sauvegardes (permissions « Voir le salon » et « Voir les anciens messages ») ; sinon, supprime les anciennes à la main, une fois.

Ces durées sont annoncées dans la [politique de confidentialité](privacy.md) : à changer ensemble (`cogs/retention.py`, `cogs/backup.py`).

### Restaurer une sauvegarde

Sur le VPS, dans le dossier du bot, après avoir téléchargé le fichier voulu depuis le salon :

```bash
gunzip botdiff-2026-12-03-0400.db.gz                            # → botdiff-2026-12-03-0400.db
docker compose stop botdiff
docker cp botdiff-2026-12-03-0400.db "$(docker compose ps -aq botdiff)":/app/data/botdiff.db
docker compose start botdiff
```

Les droits du fichier sont remis en place au démarrage. Si la sauvegarde vient d'une version plus ancienne du bot, les migrations manquantes s'appliquent toutes seules. Avant de restaurer, garde une copie de la base actuelle : `docker cp "$(docker compose ps -aq botdiff)":/app/data/botdiff.db ./botdiff-avant-restauration.db`.

## Logs

Les logs contiennent des noms et des identifiants Discord et Riot : ils sont gardés **30 jours au plus**. Docker ne peut les limiter que par taille, donc `docker-compose.yml` en garde 12 Mo (`logging`). Même sans activité, le bot écrit environ 0,5 Mo par jour : la limite est atteinte en 25 jours au plus, et plus vite sur un bot actif (environ une semaine). `tests/test_log_retention.py` vérifie ce calcul.

- Chaque déploiement qui modifie le bot crée un nouveau conteneur, et supprime donc les logs précédents.
- Si le bot est arrêté longtemps, ses logs ne tournent plus : `docker compose down` les supprime (pas la base).
- Un outil qui recopie ces logs (monitoring) doit appliquer sa propre limite de 30 jours.

## Changer de clé Riot

Riot chiffre les identifiants des comptes (PUUID) pour chaque clé : avec une autre, ceux de la base peuvent être refusés. Rien à faire à la main : mettre la nouvelle clé dans le `.env`, puis redémarrer (`docker compose up -d`). Avant de se connecter à Discord, le bot vérifie un PUUID enregistré avec la clé actuelle. S'il n'est pas reconnu :

1. il sauvegarde la base dans `/app/data/backups/` (volume `botdiff_data`), et dans le salon des sauvegardes s'il y en a un. Si la sauvegarde ne peut pas être écrite, rien n'est changé ;
2. il vide la partie Riot de son cache, qui se retélécharge au besoin ;
3. il retrouve chaque joueur par son Riot ID et remplace son PUUID partout. LP, séries, objectifs, classement et liens Discord sont gardés.

Il faut environ deux requêtes par compte : le bot est hors ligne pendant ce temps (quelques secondes, ou plusieurs minutes avec beaucoup de joueurs et une clé de développement).

- **Joueur introuvable** : pseudo changé juste avant la clé, ou repris par un autre compte (le bot compare avec la dernière partie connue). Ses données sont gardées, mais ses alertes sont en pause : il est nommé dans les logs et dans le salon des sauvegardes, et marqué ⚠️ dans `/list`. Le bot réessaie à chaque démarrage.
- **Arrêt au milieu** : le démarrage suivant reprend là où il en était. Si Riot est en panne, le bot démarre et réessaie toutes les 10 minutes.
- **PUUID toujours reconnus** (même clé, par exemple) : rien ne change.

Pour revenir en arrière, remettre l'ancienne clé : le bot fait la même opération dans l'autre sens.

## Déploiement automatique (GitHub Actions)

Le workflow `.github/workflows/deploy.yml` :

1. sur chaque **pull request** : lance `ruff` et `pytest` ;
2. sur chaque **push sur `main`** (donc chaque merge) : lance les tests, puis, s'ils passent, calcule la nouvelle version (voir plus bas) et se connecte en SSH au VPS pour faire `git pull` et `docker compose up -d --build` ;
3. après un déploiement réussi : publie la release GitHub de la nouvelle version et annonce les changements dans le salon **#github** (voir plus bas).

On peut aussi relancer un déploiement à la main : onglet *Actions* → *CI / Déploiement* → *Run workflow*, ou `gh workflow run deploy.yml`. Ça redémarre le bot (utile après avoir changé un réglage sur le portail Discord), sans nouvelle annonce.

### Secrets

À créer dans l'environnement GitHub `production` (*Settings → Environments*), ou avec `gh secret set <NOM> --env production` :

| Secret | Contenu |
| --- | --- |
| `VPS_HOST` | IP ou domaine du VPS |
| `VPS_USER` | utilisateur SSH (membre du groupe `docker`) |
| `VPS_PORT` | port SSH (facultatif, `22` par défaut) |
| `VPS_APP_DIR` | chemin du dépôt cloné sur le VPS |
| `VPS_SSH_KEY` | clé privée dédiée au déploiement |
| `VPS_KNOWN_HOSTS` | sortie de `ssh-keyscan -p <port> <host>`, lancée depuis ta machine |
| `DISCORD_NEWS_WEBHOOK` | URL du webhook du salon #github (facultatif) |

### Versions

Les versions sont les tags git `vX.Y.Z`, chacun avec sa [release GitHub](https://github.com/obitw/botdiff/releases) qui liste ses changements. Rien à faire à la main : à chaque déploiement, `.github/scripts/release.py` lit les titres mergés depuis le dernier tag et choisit le numéro suivant d'après leur préfixe :

| Titres depuis la dernière version | Nouvelle version |
| --- | --- |
| un `!` après le préfixe (`feat!:`, `fix!:`…) : changement incompatible | `2.0.0` |
| au moins un `feat:` | `1.5.0` |
| au moins un `fix:`, `perf:`, `refactor:` ou un titre sans préfixe | `1.4.3` |
| seulement des `docs:`, `test:`, `ci:`, `chore:` | aucune, le bot reste en `1.4.2` |

Le déploiement écrit la version dans un fichier `VERSION` sur le VPS (ignoré par git), copié dans l'image. Le bot l'affiche en statut Discord (`v1.4.2`) et dans son log de démarrage ; sans ce fichier (en local), c'est `dev`. L'annonce #github l'affiche en pied de message.

Pour voir la version que publiera le prochain déploiement : `python3 .github/scripts/release.py`.

### Annonces dans #github

Après chaque déploiement, `.github/scripts/announce.py` poste dans #github la liste des changements déployés :

- le **titre de chaque pull request** mergée, avec son lien ;
- ou le message du commit, pour un push direct sur `main`.

Le préfixe du titre devient un emoji : `feat:` ✨, `fix:` 🐛, `perf:` ⚡, `refactor:` ♻️, `docs:` 📝, `test:` 🧪, `ci:` ⚙️, `chore:` 🔧. D'où l'intérêt de titres de PR clairs.

Pour créer le webhook : paramètres du salon → *Intégrations* → *Webhooks* → *Nouveau webhook* → *Copier l'URL*, puis `gh secret set DISCORD_NEWS_WEBHOOK --env production`. Sans ce secret, l'étape ne fait rien. Si l'envoi échoue, le déploiement reste réussi.

Pour tester le message sans rien envoyer :

```bash
ANNOUNCE_DRY_RUN=1 GITHUB_REPOSITORY=obitw/botdiff python3 .github/scripts/announce.py <sha avant> <sha après>
```

## Branche `main` protégée

Sur `main` :

- on passe **par une pull request** (pas de push direct, sauf pour l'admin du dépôt) ;
- le check **`tests`** doit passer avant de merger ;
- **aucune approbation** n'est exigée : chaque collaborateur peut merger sa PR lui-même ;
- force-push et suppression de `main` interdits.
