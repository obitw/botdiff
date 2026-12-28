# Development

## Run locally

```bash
pip install -r requirements-dev.txt
BOTDIFF_DATA_DIR=./data python main.py   # with a filled-in .env (ideally a test Discord bot)
```

To try a branch without touching the production bot, create a second bot on the Discord portal, invite it to a test server and put its token in your `.env`.

## Tests and lint

```bash
pytest                                # all tests, offline
ruff check . && ruff format --check .
```

No test touches the network: the Riot API, Discord and Data Dragon are mocked (`tests/conftest.py`). CI runs `ruff check .`, `ruff format --check .` and `pytest` on every PR.

## Architecture

```
main.py               entry point: reads the .env, starts the bot
bot.py                BotDiff class: loads the cogs, persistent buttons, command translation
command_sync.py       slash commands sent to Discord only when they change (fingerprint in data/commands.sha256)
i18n.py               bot texts (fr / en), variant picking, slash command translation
messages/             variant messages: dozens of phrasings per situation and language
cogs/commands.py      slash commands
cogs/goals.py         /goal command (part of CommandsCog)
cogs/accounts.py      account a command is about: name and tag, tracked player, linked account
cogs/mention.py       reply to a bare mention of the bot (@BotDiff): points to /help
cogs/backup.py        database backup to a Discord channel (4:00 and on startup)
cogs/tracking.py      tracking loop (every 2 min), alerts, ranks, tilt, Monday recap, 19:00 goal check, midnight LP recap, session recaps
services.py           profile / history loading, errors shown to the user
riot_api.py           Riot API client: rate limiter, game cache
disk_cache.py         disk cache (cache.db): games, Riot ID → PUUID, lolalytics averages
key_change.py         new Riot API key: replaces the saved PUUIDs at startup
lolalytics.py         per champion, rank and role averages read from lolalytics.com (/champion)
models.py             game data (Match, Participant, PlayerRef, LiveGame)
ranks.py              rank comparison, LP, rank up / down messages
lp_history.py         LP over time: changes, peak (/profile)
daily_lp.py           daily LP recap: day boundaries, LP per player
leaderboard.py        weekly leaderboard: week boundaries, sorting
goals.py              rank goals: distance, progress, state, deadlines
sessions.py           play sessions: splitting, verdict ("should have stopped"…)
database.py           SQLite storage and migrations
version.py            bot version, read from the VERSION file written by the deployment
embeds/               Discord rendering
  cards.py            card of one game (alert)
  message.py          sending cards: frameless images (Components V2)
  match.py            full alert, "Details" table
  history.py          /history
  profile.py          /profile
  lp.py               LP in /profile: changes, peak
  lp_chart.py         LP graph (PIL)
  champion.py         /champion: stats on a champion against lolalytics
  live.py             game started alert
  example.py          made-up alerts of /test_alert
  help.py             /help: getting started, commands by group
  compare.py          /compare: two players face to face
  daily_lp.py         daily LP recap
  versus.py           /compare card: both champions, score and stats
  leaderboard.py      /leaderboard and Monday recap
  goals.py            goals (/goal, daily check)
  session.py          session recap
  views.py            Profile / Details / DPM.LOL buttons
  images.py           image download and cache (items, champions, emblems)
  draw.py             drawing tools: font, colors, bars; illustrate() (image + text version)
  pictures.py         card drawing (PIL), no network or database
  rank_banner.py      tier change banner
assets/fonts/         card font: Barlow Condensed (OFL license, included)
  utils.py            colors, queue names, HTTP session, Data Dragon version and champions
.github/workflows/    CI and deployment
.github/scripts/      version computation and update announcements in #github
tools/apercus.py      screenshots of the messages for the docs (docs/images/)
tests/                pytest tests
```

## Illustrated cards

A card is a drawing function in `embeds/pictures.py` (plain data in, a PIL image out) and a text version, the original embed. `draw.illustrate(embed, name, draw, sentence)` draws in a thread and returns `(embed, files)`: the image instead of the text, and the text as alt text. If drawing fails, the text embed is sent as is.

`card_message(embeds, files, view, sentence)` (`embeds/message.py`) turns them into `send()` arguments. The message uses Components V2, because in an embed Discord puts a grey margin around the image. So the color bar is drawn in the image, on the left.

- Width: 1000 px. On a phone, about 400 are left: 30 px text reads at 12 px. Above 750 px high, Discord may shrink the image.
- Characters missing from Barlow Condensed (Korean, Chinese, Cyrillic…) are drawn with a system font (`FALLBACK_FONTS`), installed by the `Dockerfile`.
- In tests, `embeds_of(message)` gives the text version of the cards, `texts_of(message)` the texts shown around the images.

## Docs screenshots

The images in `docs/images/` are generated by the bot's real rendering code, with fictional players, then captured with headless Firefox:

```bash
python -m tools.apercus   # from the repository root; requires Firefox and network access (Data Dragon icons)
```

Each screenshot is made in English (`images/x.png`, used by the English pages and the README) and in French (`images/x.fr.png`, picked automatically for the French pages by mkdocs-static-i18n). Pages always reference `images/x.png`. Run it again when the look of a message changes, and commit the images.

## Add a command

1. Write it in `cogs/commands.py` with `@app_commands.command` (for several actions, prefer a choice parameter like `/goal`'s `action` over an `app_commands.Group`: each subcommand would show up as one more entry in Discord's list).
2. Description and parameters **in English**, wrapped in `_()` (`from discord.app_commands import locale_str as _`), and their French translation in `COMMAND_TEXTS_FR` (`i18n.py`). A test fails if one is missing.
3. Messages sent go through `t(lang, "key")` (see below), with `lang = self.lang(interaction)`.
4. For a restricted command: `@app_commands.default_permissions(manage_guild=True)`.
5. Add its name in `COMMAND_GROUPS` (`embeds/help.py`, for `/help`) and in `tests/test_startup.py`, tests in `tests/`, and a line in [Commands](commands.md) (English and French pages).
6. Nothing to do for Discord: at startup, the bot sees that the commands changed (new command, option, description or translation) and sends them. Otherwise it doesn't resend them.

## Texts and translations

No user-facing text is hard-coded: everything is in `MESSAGES`, in `i18n.py`.

```python
# i18n.py
"added": {
    "fr": "✅ **{player}** est maintenant surveillé !",
    "en": "✅ **{player}** is now being tracked!",
},

# in the code
await interaction.followup.send(t(lang, "added", player=player.display))
```

- every key must exist in `fr` **and** `en`, with the **same** `{parameters}` (checked by `tests/test_i18n.py`);
- errors shown to the user: `raise UserFacingError("key", param=...)`;
- logs (`logger.info`…) stay in French, untranslated.

### Variant messages

Messages that come back often (alerts, goals, session recaps) have dozens of phrasings, in `messages/<language>/<key>.txt`: one per line, the first one contains all the parameters. The bot picks one at random, without reusing the last ones used on the server:

```python
text = self.bot.variants.pick(guild_id, lang, "tilt", player=..., count=4)
```

For a new situation, create both files (`fr` and `en`). The format, the tone and the list of situations are in [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md), and `tests/test_messages.py` checks the files (at least 50 phrasings of 120 characters at most, one emoji at most, no duplicates, known parameters).

Phrasings that only make sense in one game mode go in `<key>_<mode>.txt`: `_ranked` (LP, climb, ladder…), `_aram`, `_arena`. In that mode the bot draws from both files (`variant_key(key, match.mode)`, modes in `models.game_mode_of`), otherwise from `<key>.txt` only.

For a very good or very bad game (`Match.performance`, thresholds in `models.py`), the end-of-game alert draws **only** from `game_won_carry` / `game_won_carried` or `game_lost_unlucky` / `game_lost_feed` (and their `game_won_many_…`, `game_lost_many_…` versions).

## Database and migrations

The SQLite database is versioned with `PRAGMA user_version`. To change the schema:

1. add a `_migration_N_…` function in `database.py`, at the **end** of the `MIGRATIONS` list;
2. update `schema_version` in `tests/test_database.py`.

Migrations apply on their own at startup. **Watch out for conflicts**: if two PRs each add migration number N, the second one to be merged must renumber its own to N+1.

| Table | Content |
| --- | --- |
| `tracked_players` | tracked players per server: Riot ID, PUUID, last game, streak, rank, LP, linked Discord member, last announced live game |
| `config` | alert channel of each server |
| `match_results` | result of each detected game (leaderboard) |
| `guild_settings` | language of each server |
| `guild_options` | on/off settings of each server (`/settings`), only the ones that were changed; defaults in `GUILD_OPTIONS` |
| `goals` | rank goal of each account (target rank, starting LP, deadline) |
| `lp_history` | LP of each account after its Solo/Duo ranked games (`/profile` graph) |

## Contributing

1. Create a branch from `main`: `git switch -c feat/my-feature`.
2. Open a PR. Its **title** will appear in the #github announcement and the release notes: give it a prefix (`feat:`, `fix:`, `perf:`…) and a clear description, for example `feat: weekly awards`. The prefix also decides the next version number ([Versions](installation.md#versions)).
3. When the `tests` check is green, merge it yourself (no approval required). The bot is deployed automatically.
4. If `main` moved in the meantime (conflict), run `git merge origin/main` in your branch and resolve the conflicts; mind the migration numbers and the new texts to put in `i18n.py`.

## Online documentation

The site https://obitw.github.io/botdiff/ is built by [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) from the `docs/` folder and `mkdocs.yml`. The `.github/workflows/docs.yml` workflow checks it on every PR (`mkdocs build --strict`) and publishes it to the `gh-pages` branch on every merge to `main`.

The site is bilingual with [mkdocs-static-i18n](https://ultrabug.github.io/mkdocs-static-i18n/): English by default (`page.md`), French under `/fr/` (`page.fr.md`). Every page exists in both languages; keep them in sync.

To view it locally:

```bash
pip install -r requirements-docs.txt
mkdocs serve   # http://127.0.0.1:8000
```

The homepage has its own layout: `overrides/home.html` and `docs/stylesheets/home.css`. Its texts are in the header of `docs/index.md` and `docs/index.fr.md` (`home:`); the Markdown below it (steps, FAQ) is written like any other page.

A new page goes in `docs/` (both `page.md` and `page.fr.md`), then in the `nav` section of `mkdocs.yml`, with its French title in `nav_translations`.
