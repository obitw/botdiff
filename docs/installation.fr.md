# Installation et déploiement

!!! info "Pas besoin d'héberger le bot pour l'utiliser"
    Pour simplement utiliser BotDiff, [invitez le bot public](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) sur votre serveur. Cette page explique comment faire tourner **votre propre instance**.

## Prérequis

- Docker et Docker Compose ;
- un bot Discord, créé sur le [portail développeur](https://discord.com/developers/applications) :
  - scopes `bot` et `applications.commands` ;
  - permissions `Send Messages`, `Embed Links`, `Attach Files`, `Use Application Commands` ;
- une clé API Riot ([portail développeur Riot](https://developer.riotgames.com/)). Une clé de développement expire toutes les 24 h : pour un usage permanent, il faut une clé personnelle ou de production.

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
| `RIOT_PLATFORM` | `euw1` | Serveur de jeu à utiliser quand celui d'un joueur n'est pas détecté |
| `RIOT_REGION` | déduite | Région de recherche des comptes, déduite du serveur (`euw1` → `europe`) |
| `RIOT_RATE_LIMITS` | `20:1,100:120` | Limites de débit de la clé (`requêtes:secondes`) |
| `MAX_PLAYERS_PER_GUILD` | `25` | Joueurs suivis au maximum par serveur Discord (`0` : sans limite) |
| `BOTDIFF_DATA_DIR` | `/app/data` | Dossier de la base et du cache |
| `BOTDIFF_TIMEZONE` | `Europe/Paris` | Fuseau horaire du classement et des messages quotidiens |
| `BOTDIFF_FORCE_SYNC` | | `1` pour renvoyer les commandes slash à Discord au démarrage |
| `BACKUP_WEBHOOK` | | Webhook Discord des [sauvegardes](#sauvegardes-de-la-base) (facultatif) |
| `CLIPS_URL` | | Adresse du service de [clips](#clips) (facultatif) |

## Docker

```bash
docker compose logs -f                     # logs
docker compose restart                     # redémarrer
git pull && docker compose up -d --build   # mettre à jour à la main
```

Les données sont dans le volume `botdiff_data`.

## Clips

Les [clips](how-it-works.md#clips) sont calculés par un second conteneur, `clips`. Pour l'activer, ajoute ces deux lignes au `.env`, puis relance `docker compose up -d --build` :

```
COMPOSE_PROFILES=clips
CLIPS_URL=http://clips:8080
```

Prévois 2 Go de mémoire et 2 Go de disque. Un clip prend environ 3 minutes sur 2 cœurs, sans carte graphique ; le bot reste prioritaire.

Pour les couper partout, retire ces lignes, puis lance `docker compose up -d` et `docker compose rm -sf clips`.

!!! warning "Droits de Riot"
    Les vidéos montrent les modèles et la carte de League of Legends. Les [règles de Riot](https://www.riotgames.com/en/legal) sur l'usage de ses images dans une application sont strictes : à toi de décider si tu les actives.

    BotDiff was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.

## Sauvegardes de la base

Le bot peut envoyer une copie de sa base dans un salon Discord **privé**, chaque nuit à 4 h et à chaque démarrage. Pour l'activer, ajoute l'URL du webhook du salon dans le `.env`, puis relance `docker compose up -d` :

```
BACKUP_WEBHOOK=https://discord.com/api/webhooks/...
```

⚠️ Ne mets jamais cette URL dans le dépôt, et garde le salon privé : la base contient les ID Discord des membres et les comptes suivis.

### Restaurer une sauvegarde

Télécharge le fichier depuis le salon, puis, dans le dossier du bot :

```bash
gunzip botdiff-2026-12-03-0400.db.gz
docker compose stop botdiff
docker cp "$(docker compose ps -aq botdiff)":/app/data/botdiff.db ./avant-restauration.db   # copie de la base actuelle
docker cp botdiff-2026-12-03-0400.db "$(docker compose ps -aq botdiff)":/app/data/botdiff.db
docker compose start botdiff
```

Une sauvegarde d'une ancienne version du bot marche aussi.

## Changer de clé Riot

Mets la nouvelle clé dans le `.env`, puis relance `docker compose up -d`. Riot donne d'autres identifiants de comptes à chaque clé : le bot sauvegarde la base dans `/app/data/backups/`, puis les remplace tout seul. Il peut rester hors ligne quelques minutes.

Un joueur introuvable garde ses données, mais ses alertes sont en pause : il est marqué ⚠️ dans `/list`, et le bot réessaie à chaque démarrage.

## Déploiement automatique (GitHub Actions)

Sur chaque pull request, `.github/workflows/deploy.yml` lance `ruff` et `pytest`. À chaque merge sur `main`, il déploie aussi le bot sur le VPS en SSH, publie la release et annonce les changements dans #github.

Pour redéployer à la main : `gh workflow run deploy.yml`.

### Secrets

À créer dans l'environnement GitHub `production`, ou avec `gh secret set <NOM> --env production` :

| Secret | Contenu |
| --- | --- |
| `VPS_HOST` | IP ou domaine du VPS |
| `VPS_USER` | utilisateur SSH (membre du groupe `docker`) |
| `VPS_PORT` | port SSH (facultatif, `22` par défaut) |
| `VPS_APP_DIR` | chemin du dépôt cloné sur le VPS |
| `VPS_SSH_KEY` | clé privée dédiée au déploiement |
| `VPS_KNOWN_HOSTS` | sortie de `ssh-keyscan -p <port> <host>`, lancée depuis ta machine |
| `DISCORD_NEWS_WEBHOOK` | webhook du salon #github, pour les annonces (facultatif) |

### Versions

Chaque déploiement choisit le numéro de version d'après les titres des PR mergées depuis la dernière :

| Titres depuis la version `1.4.2` | Nouvelle version |
| --- | --- |
| un `!` après le préfixe (`feat!:`, `fix!:`…) : changement incompatible | `2.0.0` |
| au moins un `feat:` | `1.5.0` |
| au moins un `fix:`, `perf:`, `refactor:` ou un titre sans préfixe | `1.4.3` |
| seulement des `docs:`, `test:`, `ci:`, `chore:` | aucune |

Ces titres sont repris dans la [release GitHub](https://github.com/obitw/botdiff/releases) et l'annonce #github. Le bot affiche sa version dans son statut Discord.
