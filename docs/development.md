# Development

## Run locally

```bash
pip install -r requirements-dev.txt
BOTDIFF_DATA_DIR=./data python main.py   # with a filled-in .env
```

Use a test Discord bot, on a test server, rather than the production bot.

## Tests and lint

```bash
pytest                                # offline: Riot, Discord and Data Dragon are mocked
ruff check . && ruff format --check .
```

CI runs the same commands on every PR.

## Architecture

```
main.py, bot.py       bot startup
cogs/                 slash commands, tracking loop (tracking.py), backups
services.py           profile and history loading, errors shown to the user
riot_api.py           Riot API client: rate limits, cache
disk_cache.py         disk cache (cache.db)
lolalytics.py         averages per champion
predictions.py        predictions: points and ranking
panel.py              live panel, edited on every cycle
year_history.py, year_recap.py
                      yearly recap: games fetched at night, then calculations
webhooks.py           alerts sent under the player's name
key_change.py         Riot API key change
models.py             game data
ranks.py, seasons.py, goals.py, sessions.py, leaderboard.py, daily_lp.py, lp_history.py
                      calculations, without Discord or network
database.py           SQLite database and migrations
i18n.py, messages/    texts in French and English
emojis.py             small icons inside texts (the bot's Discord emojis)
embeds/               messages and cards: one file per message
  draw.py             drawing tools
  pictures.py         card drawing
  images.py           image download
tools/apercus.py      docs screenshots
.github/              CI, deployment, versions
```

## Illustrated cards

Each card has a drawing function (`embeds/pictures.py`) and a text version, sent if drawing fails. `draw.illustrate()` makes the image, `card_message()` prepares the message.

A card is 1000 units wide (2 px per unit). To stay readable on a phone: text at size 30 or so, and less than 750 high.

In tests, `embeds_of(message)` gives the text version of the cards, `texts_of(message)` the texts around them.

## Docs screenshots

Run again when the look of a message changes (requires Firefox and network access):

```bash
python -m tools.apercus
```

Each screenshot is made in English (`x.png`) and in French (`x.fr.png`). Pages always reference `x.png`. Animated alerts are `x.webp`.

## Add a command

1. Write it in `cogs/commands.py`, with `@app_commands.default_permissions(manage_guild=True)` if it's restricted. For several actions, prefer a choice parameter (like `/goal`) to a group of subcommands.
2. Write its description and parameters in English in `_()`, and their translation in `COMMAND_TEXTS_FR` (`i18n.py`).
3. Add its name in `COMMAND_GROUPS` (`embeds/help.py`) and in `tests/test_startup.py`.
4. Add tests, and a line in [Commands](commands.md), in French and English.

The bot sends new commands to Discord at startup.

## Texts and translations

No user-facing text is hard-coded: everything is in `MESSAGES` (`i18n.py`), in `fr` and `en`, with the same `{parameters}`.

```python
await interaction.followup.send(t(lang, "added", player=player.display))
raise UserFacingError("key", param=...)  # error shown to the user
```

Logs stay in French.

### Variant messages

Frequent messages have dozens of phrasings, one per line in `messages/<language>/<key>.txt`. The bot picks one at random, avoiding the most recent ones. To add one, add a line: the rules are in [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md).

## Database and migrations

To change the schema:

1. add a `_migration_N_…` function at the **end** of `MIGRATIONS` (`database.py`);
2. update `schema_version` in `tests/test_database.py`.

Migrations apply at startup. If two PRs add migration number N, the second one to be merged takes N+1.

## Logs

On top of the usual logs, the bot writes JSON lines for monitoring:

| Line | Content |
| --- | --- |
| `CMD` | each command: author, options, result, duration |
| `EVT` | each automatic message: alert, recap, leaderboard… |
| `RIOT` | Riot API usage, every minute |
| `STORAGE` | disk space used, every 10 minutes |

## Contributing

1. Create a branch from `main`: `git switch -c feat/my-feature`.
2. Open a PR with a clear title and a prefix, for example `feat: weekly awards`. It decides the [version number](installation.md#versions) and appears in the announcement.
3. An AI reviews the PR and comments on the lines at fault. Fix what it marks 🔴, or reply if it is wrong.
4. When the `tests` check is green, merge it yourself: the bot is deployed automatically.

## Online documentation

The [site](https://obitw.github.io/botdiff/) is built from `docs/` and published on every merge. Every page exists in English (`page.md`) and French (`page.fr.md`). A new page also goes in `nav` and `nav_translations` (`mkdocs.yml`).

```bash
pip install -r requirements-docs.txt
mkdocs serve   # http://127.0.0.1:8000
```

The homepage texts are in the header of `docs/index.md` and `docs/index.fr.md`, its layout in `overrides/home.html`.
