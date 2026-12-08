<p align="center"><img src="docs/images/avatar.png" alt="BotDiff" width="120"></p>

# BotDiff

Discord bot that follows League of Legends accounts. It tells you when a player starts a game, and at the end of every game it posts an alert in a channel: champion, KDA, CS, damage, items and LP gained or lost. It also announces rank changes, win and lose streaks and tilts, tells the story of everyone's session when they stop playing, keeps a weekly leaderboard of the tracked players and tracks everyone's rank goals.

**[➕ Add BotDiff to your Discord server](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands)** · [📖 Documentation](https://obitw.github.io/botdiff/) · [🇫🇷 Documentation en français](https://obitw.github.io/botdiff/fr/)

Commands work as slash commands (`/history`) or with the `$` prefix, like Mudae (`$history Faker#T1`). The bot speaks French (default) or English (`/language en`).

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
    <td align="center"><img src="docs/images/details.png" alt="Details button"><br>📊 Details button</td>
    <td align="center"><img src="docs/images/rang.png" alt="Rank change"><br>Rank change</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/session.png" alt="Session recap"><br>Session recap</td>
    <td align="center"><img src="docs/images/tilt.png" alt="Tilt alert"><br>Tilt alert</td>
  </tr>
</table>

<sub>Rendered by the bot's own code with fictional players (<code>python -m tools.apercus</code>).</sub>

## Quick start

The easiest way: [invite the bot](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands), then `/setup_channel` in the alert channel and `/add Faker T1` for each player to follow.

To host your own instance:

```bash
cp .env.example .env   # fill in DISCORD_TOKEN and RIOT_API_KEY
docker compose up -d
```

Then, on Discord: `/setup_channel` in the alert channel, and `/add Faker T1` for each player to follow.

## Commands

| Slash | With `$` | What it does |
| --- | --- | --- |
| `/add` | `$add Faker#T1` | Track a player |
| `/remove` | `$remove Faker` | Stop tracking a player |
| `/list` | `$list` | List the tracked players |
| `/link` | `$link Faker` | Link a tracked account to a Discord member |
| `/unlink` | `$unlink Faker` | Remove that link |
| `/history` | `$history` | Last 5 games (without a name: your linked account) |
| `/profile` | `$profile` | Ranks, averages, favorite champions |
| `/champion` | `$champion Ahri` | Your stats on a champion against the average at your rank (lolalytics) |
| `/leaderboard` | `$leaderboard last week` | This week's leaderboard |
| `/goal` | `$goal set platinum IV 31/12` | Rank goals: set one, see one (`show`), whole server (`all`), give up (`remove`) |
| `/setup_channel` 🔒 | `$setup_channel` | Choose the alert channel |
| `/language` 🔒 | `$language en` | Bot language on the server |
| `/test_alert` 🔒 | `$test_alert Faker#T1 session` | Preview an alert (end of game or session recap) |

🔒: restricted to members with the "Manage Server" permission. **Every** command works with `$`.

## Documentation

📖 **Online documentation: https://obitw.github.io/botdiff/** (English, with a French version)

- [Commands](docs/commands.md): every command in detail, and how to write the arguments with `$`
- [How it works](docs/how-it-works.md): alerts, ranks, tilt, session recap, leaderboard, rank goals, linked accounts, language
- [Installation and deployment](docs/installation.md): configuration, Docker, CI/CD, secrets, #github announcements
- [Development](docs/development.md): architecture, tests, adding a command, translations, migrations, contributing

## Legal

BotDiff isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
