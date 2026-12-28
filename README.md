<div align="center">

<img src="docs/images/avatar.png" alt="BotDiff" width="120">

# BotDiff

**A Discord bot that follows League of Legends accounts and posts every game, rank change and tilt in your server.**

[![Version](https://img.shields.io/github/v/release/obitw/botdiff?label=version&color=C89B3C&logo=leagueoflegends&logoColor=white)](https://github.com/obitw/botdiff/releases)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-A42E2B?logo=gnu&logoColor=white)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/obitw/botdiff/deploy.yml?branch=main&label=CI&logo=githubactions&logoColor=white)](https://github.com/obitw/botdiff/actions/workflows/deploy.yml)
[![Docs](https://img.shields.io/github/actions/workflow/status/obitw/botdiff/docs.yml?branch=main&label=docs&logo=materialformkdocs&logoColor=white)](https://obitw.github.io/botdiff/)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![discord.py 2.7](https://img.shields.io/badge/discord.py-2.7-5865F2?logo=discord&logoColor=white)
![Riot API](https://img.shields.io/badge/Riot%20API-League%20of%20Legends-D32936?logo=riotgames&logoColor=white)
![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
[![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)](https://github.com/astral-sh/ruff)
![Languages: FR · EN](https://img.shields.io/badge/lang-FR%20%C2%B7%20EN-informational)
[![Last commit](https://img.shields.io/github/last-commit/obitw/botdiff)](https://github.com/obitw/botdiff/commits/main)

[![Add to Discord](https://img.shields.io/badge/➕%20Add%20to%20Discord-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands)
[![Top.gg](https://img.shields.io/badge/⬆️%20Top.gg-FF3366?style=for-the-badge)](https://top.gg/bot/1483480810429485146)
[![Documentation](https://img.shields.io/badge/📖%20Documentation-526CFE?style=for-the-badge)](https://obitw.github.io/botdiff/)
[![Documentation FR](https://img.shields.io/badge/🇫🇷%20En%20français-0055A4?style=for-the-badge)](https://obitw.github.io/botdiff/fr/)

[Preview](#preview) · [Features](#features) · [Quick start](#quick-start) · [Commands](#commands) · [Documentation](#documentation)

</div>

It tells you when a player starts a game, and at the end of every game it posts an alert in a channel: champion, KDA, CS, damage, items and LP gained or lost. It also announces rank changes, win and lose streaks and tilts, tells the story of everyone's session when they stop playing, keeps a weekly leaderboard of the tracked players and tracks everyone's rank goals.

> [!TIP]
> The bot speaks English or French: it picks the language of whoever sets it up, and `/language` changes it.

## Preview

<p align="center"><img src="docs/images/alerte.png" alt="End-of-game alert" width="560"></p>

<table>
  <tr>
    <td align="center"><img src="docs/images/live.png" alt="Game started alert"><br>Game started alert</td>
    <td align="center"><img src="docs/images/champion.png" alt="/champion"><br><code>/champion</code></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/profile.png" alt="/profile"><br><code>/profile</code></td>
    <td align="center"><img src="docs/images/history.png" alt="/history"><br><code>/history</code></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/leaderboard.png" alt="/leaderboard"><br><code>/leaderboard</code></td>
    <td align="center"><img src="docs/images/goals.png" alt="/goals"><br><code>/goals</code></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/details.png" alt="Details button"><br>Details button</td>
    <td align="center"><img src="docs/images/rang.png" alt="Rank change"><br>Rank change</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/session.png" alt="Session recap"><br>Session recap</td>
    <td align="center"><img src="docs/images/tilt.png" alt="Tilt alert"><br>Tilt alert</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/compare.png" alt="/compare"><br><code>/compare</code></td>
    <td align="center"><img src="docs/images/daily_lp.png" alt="Daily LP recap"><br>Daily LP recap</td>
  </tr>
</table>

<sub>Rendered by the bot's own code with fictional players (<code>python -m tools.apercus</code>).</sub>

## Features

| | |
| --- | --- |
| 🎮 **Live games** | An alert as soon as a tracked player starts a game |
| 📊 **End-of-game alerts** | Champion, KDA, items, LP gained or lost, a rating out of 10, a jab if one of yours was the worst player of the game, and a Details button |
| 🏅 **Ranks** | Promotions and demotions announced in the channel |
| 🔥 **Streaks & tilt** | Win and lose streaks, and a warning when someone is tilting |
| 📖 **Session recap** | The story of everyone's session once they stop playing |
| 🌃 **Daily LP recap** | Who gained and who lost LP, every night |
| 🏆 **Leaderboard** | Weekly podium of the tracked players, with a Monday recap |
| 🎯 **Rank goals** | Set a target rank and a deadline, follow everyone's progress |
| ⚔️ **Face to face** | `/compare` two players: rank, winrate, KDA, damage, rating… and a verdict |
| 🧪 **Champion stats** | Your stats on a champion against the average at your rank (lolalytics) |

## Quick start

The easiest way: [invite the bot](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands), then `/setup_channel` in the alert channel and `/add Faker T1` for each player to follow.

To host your own instance:

```bash
cp .env.example .env   # fill in DISCORD_TOKEN and RIOT_API_KEY
docker compose up -d
```

Then, on Discord: `/setup_channel` in the alert channel, and `/add Faker T1` for each player to follow. `/help` sums it all up in Discord.

Each server can track up to 25 players by default; change it with `MAX_PLAYERS_PER_GUILD` in `.env`.

## Commands

| Command | What it does |
| --- | --- |
| `/help` | How the bot works and list of commands |
| `/add` | Track a player |
| `/remove` | Stop tracking a player |
| `/list` | List the tracked players |
| `/link` | Link an account to a Discord member (tracks it if needed) |
| `/unlink` | Remove that link |
| `/history` | Last 5 games (without a name: your linked account) |
| `/profile` | Ranks, LP graph, averages, favorite champions |
| `/champion` | Your stats on a champion against the average at your rank (lolalytics) |
| `/compare` | Two players face to face |
| `/leaderboard` | This week's leaderboard |
| `/goal` | Rank goals: set one, see one (`show`), whole server (`all`), give up (`remove`) |
| `/setup_channel` 🔒 | Choose the alert channel |
| `/language` 🔒 | Bot language on the server |
| `/settings` 🔒 | Server settings: who can add and remove players, game started alerts |
| `/test_alert` 🔒 | Preview an alert: example, or a player's last game or session |

🔒: restricted to members with the "Manage Server" permission.

## Documentation

📖 **Online documentation: https://obitw.github.io/botdiff/** (English, with a French version)

- [Commands](docs/commands.md): every command in detail
- [How it works](docs/how-it-works.md): alerts, ranks, tilt, session recap, leaderboard, rank goals, linked accounts, language
- [Installation and deployment](docs/installation.md): configuration, Docker, CI/CD, secrets, #github announcements
- [Development](docs/development.md): architecture, tests, adding a command, translations, migrations, contributing

## License

Copyright © 2026 the [BotDiff contributors](https://github.com/obitw/botdiff/graphs/contributors). BotDiff is free software under the [GNU Affero General Public License v3.0](LICENSE): you can use, modify and host it, including your own modified version. If you make a modified version available to others (for example, a bot that runs on Discord servers), you must share its source code under the same license.

## Legal

> [!NOTE]
> BotDiff isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
