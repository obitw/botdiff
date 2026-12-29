# Installation and deployment

!!! info "You don't need to host the bot to use it"
    To simply use BotDiff, [invite the public bot](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) to your server. This page explains how to run **your own instance**.

## Requirements

- Docker and Docker Compose;
- a Discord bot, created on the [developer portal](https://discord.com/developers/applications):
  - scopes `bot` and `applications.commands`;
  - permissions `Send Messages`, `Embed Links`, `Attach Files`, `Use Application Commands`;
- a Riot API key ([Riot developer portal](https://developer.riotgames.com/)). A development key expires every 24 h: for permanent use, you need a personal or production key.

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
| `RIOT_PLATFORM` | `euw1` | Game server to use when a player's own isn't detected |
| `RIOT_REGION` | derived | Region for account lookups, derived from the server (`euw1` → `europe`) |
| `RIOT_RATE_LIMITS` | `20:1,100:120` | Key rate limits (`requests:seconds`) |
| `MAX_PLAYERS_PER_GUILD` | `25` | Maximum tracked players per Discord server (`0`: no limit) |
| `BOTDIFF_DATA_DIR` | `/app/data` | Folder of the database and the cache |
| `BOTDIFF_TIMEZONE` | `Europe/Paris` | Time zone of the leaderboard and the daily messages |
| `BOTDIFF_FORCE_SYNC` | | `1` to send the slash commands to Discord again at startup |
| `BACKUP_WEBHOOK` | | Discord webhook for [backups](#database-backups) (optional) |
| `CLIPS_URL` | | Address of the [clips](#clips) service (optional) |

## Docker

```bash
docker compose logs -f                     # logs
docker compose restart                     # restart
git pull && docker compose up -d --build   # update by hand
```

The data is in the `botdiff_data` volume.

## Clips

[Clips](how-it-works.md#clips) are rendered by a second container, `clips`. To enable it, add these two lines to `.env`, then run `docker compose up -d --build` again:

```
COMPOSE_PROFILES=clips
CLIPS_URL=http://clips:8080
```

Allow for 2 GB of memory and 2 GB of disk space. A clip takes about 3 minutes on 2 cores, without a graphics card; the bot keeps priority.

To turn clips off everywhere, remove these lines, then run `docker compose up -d` and `docker compose rm -sf clips`.

!!! warning "Riot's rights"
    The videos show League of Legends models and map. [Riot's rules](https://www.riotgames.com/en/legal) on using its art in an application are strict: it's up to you to decide whether to enable them.

    BotDiff was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.

## Database backups

The bot can send a copy of its database to a **private** Discord channel, every night at 4:00 and on every start. To enable it, add the channel's webhook URL to the `.env`, then run `docker compose up -d` again:

```
BACKUP_WEBHOOK=https://discord.com/api/webhooks/...
```

⚠️ Never put this URL in the repository, and keep the channel private: the database contains members' Discord IDs and the tracked accounts.

### Restore a backup

Download the file from the channel, then, in the bot's folder:

```bash
gunzip botdiff-2026-12-03-0400.db.gz
docker compose stop botdiff
docker cp "$(docker compose ps -aq botdiff)":/app/data/botdiff.db ./before-restore.db   # copy of the current database
docker cp botdiff-2026-12-03-0400.db "$(docker compose ps -aq botdiff)":/app/data/botdiff.db
docker compose start botdiff
```

A backup from an older version of the bot works too.

## Changing the Riot API key

Put the new key in the `.env`, then run `docker compose up -d` again. Riot gives accounts different identifiers for each key: the bot backs up the database to `/app/data/backups/`, then replaces them on its own. It may stay offline for a few minutes.

A player who can't be found keeps their data, but their alerts are paused: they are marked ⚠️ in `/list`, and the bot tries again at every start.

## Automatic deployment (GitHub Actions)

On every pull request, `.github/workflows/deploy.yml` runs `ruff` and `pytest`. On every merge to `main`, it also deploys the bot to the VPS over SSH, publishes the release and announces the changes in #github.

To redeploy by hand: `gh workflow run deploy.yml`.

### Secrets

To create in the GitHub `production` environment, or with `gh secret set <NAME> --env production`:

| Secret | Content |
| --- | --- |
| `VPS_HOST` | IP or domain of the VPS |
| `VPS_USER` | SSH user (member of the `docker` group) |
| `VPS_PORT` | SSH port (optional, `22` by default) |
| `VPS_APP_DIR` | path of the cloned repository on the VPS |
| `VPS_SSH_KEY` | private key dedicated to deployment |
| `VPS_KNOWN_HOSTS` | output of `ssh-keyscan -p <port> <host>`, run from your machine |
| `DISCORD_NEWS_WEBHOOK` | webhook of the #github channel, for announcements (optional) |

### Versions

Each deployment picks the version number from the titles of the PRs merged since the last one:

| Titles since version `1.4.2` | New version |
| --- | --- |
| a `!` after the prefix (`feat!:`, `fix!:`…): breaking change | `2.0.0` |
| at least one `feat:` | `1.5.0` |
| at least one `fix:`, `perf:`, `refactor:` or a title without prefix | `1.4.3` |
| only `docs:`, `test:`, `ci:`, `chore:` | none |

These titles are used in the [GitHub release](https://github.com/obitw/botdiff/releases) and the #github announcement. The bot shows its version in its Discord status.
