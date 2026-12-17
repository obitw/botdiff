# Installation and deployment

!!! info "You don't need to host the bot to use it"
    To simply use BotDiff, [invite the public bot](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) to your server. This page explains how to run **your own instance**.

## Requirements

- Docker and Docker Compose;
- a Discord bot, created on the [developer portal](https://discord.com/developers/applications):
  - scopes `bot` and `applications.commands`;
  - permissions `Send Messages`, `Embed Links`, `Attach Files`, `Use Application Commands`;
  - **Message Content** intent enabled (*Bot → Privileged Gateway Intents*), for `$` commands. Without it, the bot still starts, but only slash commands work (a message says so in the logs);
- a Riot API key ([Riot developer portal](https://developer.riotgames.com/)).

## Run the bot

```bash
git clone git@github.com:obitw/botdiff.git
cd botdiff
cp .env.example .env   # then fill in DISCORD_TOKEN and RIOT_API_KEY
docker compose up -d
```

Then, on the Discord server: `/setup_channel` in the alert channel, then `/add` for each player.

## Configuration (`.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DISCORD_TOKEN` | | Discord bot token |
| `RIOT_API_KEY` | | Riot API key |
| `RIOT_PLATFORM` | `euw1` | Default game server (`euw1`, `eun1`, `na1`, `kr`…). Each player's server is detected automatically; this one is only used when Riot doesn't give it |
| `RIOT_REGION` | derived | Routing region for account lookups, derived from the server (`euw1` → `europe`) |
| `RIOT_RATE_LIMITS` | `20:1,100:120` | Key rate limits (`requests:seconds`, comma-separated) |
| `MAX_PLAYERS_PER_GUILD` | `25` | Maximum number of tracked players on each Discord server (`0`: no limit). Servers already above it keep their players but can't add more |
| `BOTDIFF_DATA_DIR` | `/app/data` | Folder of the SQLite database and the cache (`cache.db`, `cache/images/`) |
| `BOTDIFF_TIMEZONE` | `Europe/Paris` | Time zone for the leaderboard weeks and the Monday recap time |
| `BOTDIFF_FORCE_SYNC` | | `1` to send the slash commands to Discord at startup even if they haven't changed (normally only done when they change) |
| `BACKUP_WEBHOOK` | | URL of a Discord webhook for database backups (optional, see below) |

## Docker

```bash
docker compose logs -f                     # logs
docker compose restart                     # restart
git pull && docker compose up -d --build   # update by hand
```

The SQLite database lives in the `botdiff_data` volume. The bot runs as a non-root user and restarts on its own if it crashes (`restart: unless-stopped`).

## Database backups

All of the bot's memory is in one SQLite file (`botdiff.db`, `botdiff_data` volume): tracked players, Discord links, channels, language, leaderboard history, goals. The cache (`cache.db` and `cache/images/`, in the same volume) is not backed up: it can be deleted at any time, the bot rebuilds it. So as not to lose it (deleted volume, VPS failure, failed migration), the bot sends it to a **private Discord channel** (#saves on the dev server):

- **every night at 4:00**, and **on every start** (so after every deployment);
- consistent copy (SQLite backup API, even while the bot is writing), compressed: `botdiff-YYYY-MM-DD-HHMM.db.gz`;
- with a summary: tracked players, servers, goals in progress, recorded games.

To enable it, add the channel's webhook URL to the `.env` **on the VPS**, then restart (`docker compose up -d`):

```
BACKUP_WEBHOOK=https://discord.com/api/webhooks/...
```

⚠️ This URL lets anyone post in the channel: never put it in the repository (it's public). The channel must stay private, because the database contains members' Discord IDs and the tracked Riot accounts.

### Automatic deletion

Every day at 5:00, and on every start, the bot deletes:

- the **backups** older than 30 days, in the channel and in `/app/data/backups/`. The 7 most recent ones are always kept, even old ones;
- the data of the **servers it left** 30 days ago or more. Being invited back cancels it, and a Discord outage doesn't count as leaving: the bot asks Discord for confirmation again just before deleting;
- the **cached games** downloaded more than 90 days ago.

The bot remembers the backups it sends. Those sent by versions before this feature are found only if it can read the backup channel ("View Channel" and "Read Message History" permissions); otherwise, delete the old ones by hand once.

These durations are announced in the [privacy policy](privacy.md): change both together (`cogs/retention.py`, `cogs/backup.py`).

### Restore a backup

On the VPS, in the bot's folder, after downloading the file you want from the channel:

```bash
gunzip botdiff-2026-12-03-0400.db.gz                            # → botdiff-2026-12-03-0400.db
docker compose stop botdiff
docker cp botdiff-2026-12-03-0400.db "$(docker compose ps -aq botdiff)":/app/data/botdiff.db
docker compose start botdiff
```

File permissions are restored at startup. If the backup comes from an older version of the bot, the missing migrations apply on their own. Before restoring, keep a copy of the current database: `docker cp "$(docker compose ps -aq botdiff)":/app/data/botdiff.db ./botdiff-before-restore.db`.

## Logs

Logs contain Discord and Riot names and IDs: they are kept for **30 days at most**. Docker can only limit them by size, so `docker-compose.yml` keeps 14 MB (`logging`). Even with no activity, the bot writes about 0.5 MB a day: the limit is reached in less than 30 days, and sooner on an active bot (about 10 days). `tests/test_log_retention.py` checks this calculation.

- Each deployment that changes the bot creates a new container, and so deletes the earlier logs.
- If the bot is stopped for a long time, its logs no longer rotate: `docker compose down` deletes them (not the database).
- A tool that copies these logs (monitoring) must apply its own limit of 30 days.

## Changing the Riot API key

Riot encrypts the accounts' identifiers (PUUIDs) for each key: with another one, those in the database can be refused. Nothing to do by hand: put the new key in the `.env`, then restart (`docker compose up -d`). Before connecting to Discord, the bot checks one saved PUUID with the current key. If it isn't recognized:

1. it backs up the database to `/app/data/backups/` (`botdiff_data` volume), and to the backup channel if there is one. If the backup can't be written, nothing is changed;
2. it empties the Riot part of its cache, which is downloaded again as needed;
3. it looks up each player by Riot ID and replaces their PUUID everywhere. LP, streaks, goals, leaderboard and Discord links are kept.

This takes about two requests per account: the bot is offline in the meantime (a few seconds, or several minutes with many players and a development key).

- **Player not found**: name changed just before the key, or taken over by another account (the bot compares with the last known game). Their data is kept, but their alerts are paused: they are named in the logs and the backup channel, and marked ⚠️ in `/list`. The bot tries again at every start.
- **Stopped halfway**: the next start picks up where it left off. If Riot is down, the bot starts and tries again every 10 minutes.
- **PUUIDs still recognized** (same key, for example): nothing changes.

To go back, put the old key back: the bot does the same operation the other way round.

## Automatic deployment (GitHub Actions)

The `.github/workflows/deploy.yml` workflow:

1. on every **pull request**: runs `ruff` and `pytest`;
2. on every **push to `main`** (so every merge): runs the tests, then, if they pass, computes the new version (see below), connects to the VPS over SSH to run `git pull` and `docker compose up -d --build`;
3. after a successful deployment: publishes the GitHub release of the new version, and announces the changes in the **#github** channel (see below).

You can also re-run a deployment by hand: *Actions* tab → *CI / Déploiement* → *Run workflow*, or `gh workflow run deploy.yml`. It restarts the bot (useful after changing a setting on the Discord portal), without a new announcement.

### Secrets

To create in the GitHub `production` environment (*Settings → Environments*), or with `gh secret set <NAME> --env production`:

| Secret | Content |
| --- | --- |
| `VPS_HOST` | IP or domain of the VPS |
| `VPS_USER` | SSH user (member of the `docker` group) |
| `VPS_PORT` | SSH port (optional, `22` by default) |
| `VPS_APP_DIR` | path of the cloned repository on the VPS |
| `VPS_SSH_KEY` | private key dedicated to deployment |
| `VPS_KNOWN_HOSTS` | output of `ssh-keyscan -p <port> <host>`, run from your machine |
| `DISCORD_NEWS_WEBHOOK` | URL of the #github channel webhook (optional) |

### Versions

Versions are git tags `vX.Y.Z`, each with a [GitHub release](https://github.com/obitw/botdiff/releases) listing its changes. Nothing to do by hand: at each deployment, `.github/scripts/release.py` reads the titles merged since the last tag and picks the next number from their prefix:

| Titles since the last version | New version |
| --- | --- |
| a `!` after the prefix (`feat!:`, `fix!:`…): breaking change | `2.0.0` |
| at least one `feat:` | `1.5.0` |
| at least one `fix:`, `perf:`, `refactor:` or a title without prefix | `1.4.3` |
| only `docs:`, `test:`, `ci:`, `chore:` | none, the bot keeps `1.4.2` |

The deployment writes the version to a `VERSION` file on the VPS (ignored by git), copied into the image. The bot shows it as its Discord status (`v1.4.2`) and in its startup log; without this file (locally), it's `dev`. The #github announcement shows it in its footer.

To see the version the next deployment will publish: `python3 .github/scripts/release.py`.

### Announcements in #github

After each deployment, `.github/scripts/announce.py` posts the list of deployed changes in #github:

- the **title of each merged pull request**, with its link;
- or the commit message, for a direct push to `main`.

The title prefix becomes an emoji: `feat:` ✨, `fix:` 🐛, `perf:` ⚡, `refactor:` ♻️, `docs:` 📝, `test:` 🧪, `ci:` ⚙️, `chore:` 🔧. Hence the point of clear PR titles.

To create the webhook: channel settings → *Integrations* → *Webhooks* → *New Webhook* → *Copy Webhook URL*, then `gh secret set DISCORD_NEWS_WEBHOOK --env production`. Without this secret, the step does nothing. If sending fails, the deployment is still successful.

To test the message without sending anything:

```bash
ANNOUNCE_DRY_RUN=1 GITHUB_REPOSITORY=obitw/botdiff python3 .github/scripts/announce.py <sha before> <sha after>
```

## Protected `main` branch

On `main`:

- changes go **through a pull request** (no direct push, except for the repository admin);
- the **`tests`** check must pass before merging;
- **no approval** is required: each collaborator can merge their own PR;
- force-push and deletion of `main` are forbidden.
