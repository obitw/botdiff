# How it works

What the bot does on its own, without anyone asking.

## Game tracking

Every **2 minutes**, the bot looks at the last 5 games of each tracked player (Riot Match-V5 API) and spots the ones it hasn't processed yet.

- **First pass** after a player is added: it records the current state (last game, rank) **without alerting**.
- If the bot was down for a long time, only the last 5 games of each player are caught up.
- A server without an alert channel (`/setup_channel`) isn't tracked: no request is made for it.
- An error on one player (account not found, API unavailable) doesn't stop the others from being processed.
- A player is tracked by their PUUID, not their name: if they change their name or tag, tracking goes on. The new Riot ID is picked up from their next game, and the next day at the latest (read again once a day). From then on, `/remove`, `/link`, `/list` and the alerts use the new name.

## Illustrated cards

Alerts and most of the bot's replies are images: champion artwork, rank emblems, bars and colors. Their content also exists as **alt text**, read by screen readers. If an image can't be drawn, the bot sends the same card as text.

`/list` and `/help` stay as text, to keep mentions and commands clickable.

## Game started alert

When a tracked player starts a game, the bot says so in the alert channel (Riot Spectator-V5 API, at the same pace as tracking: every 2 minutes). A sentence, then an illustrated card with one line per tracked player in the game: champion, rank in the game's queue (Solo/Duo or Flex, only in ranked) and current streak from 3 games (in the queues that count it, not in ARAM or Arena). The queue is shown too.

- If several tracked players are in **the same game**, there's only one alert. If they're on opposite teams, it says so (blue or red edge depending on the team).
- Each game is announced only once, even if the bot restarts while it's being played.
- No alert for custom games, the practice tool and tutorials.
- The role isn't shown: Riot only gives it once the game is over.
- A game that has already started when the player is added (or when the bot starts) is announced too.
- A server can turn this alert off with `/settings` ([details](commands.md#settings)). When it is turned back on, games already in progress aren't announced.

![Game started alert](images/live.png){ width="560" }

## End-of-game alert

For each finished game, an alert is posted in the alert channel. The sentence above the cards depends on the result: "🏆 GG **Faker#T1**, another one in the bag!" after a win, "💀 **Faker#T1** lost. Jungle's fault, obviously." after a loss. It also takes the performance into account (KDA, share of the team's kills and damage): a carry gets praised, even in a loss, and a 1/11 game gets roasted. If tracked players were on opposite teams, the sentence stays neutral. Some sentences only show up in their mode: LP and climbing in ranked, the bridge and rerolls in ARAM, the top 4 in Arena. Remakes don't get an alert.

If several tracked players were in **the same game**, there's only one message, with one card per player. As soon as the game is found for one of them, the bot rereads the others' match history, even if Riot didn't report them as in a game.

Each card is an image, with the artwork of the champion played:

- the icon of the role played (Top, Jungle, Mid, ADC or Support); nothing in modes without roles, such as ARAM and Arena;
- the champion and the result (Ahri · Victory), with the matching color; in **Arena**, the final placement (Ahri · 2nd place), a top 4 counting as a win;
- in **ranked** (Solo/Duo or Flex): the LP gained or lost and the current rank in that queue (**+21 LP** · Gold II, 54 LP);
- a current streak from 3 games (4-game win streak);
- kills, deaths and assists, with a **rating out of 10**;
- CS per minute, damage and vision score;
- the items and summoner spells;
- the queue and the duration.

![End-of-game alert](images/alerte.png){ width="560" }

**The rating** compares the player with their team: KDA (35%), damage (25%, or vision for a support if it scores higher), kill participation (20%) and share of the deaths (20%), plus half a point for a win and minus half a point for a loss. An average player is around 5. It is computed by the bot, it isn't a Riot rating.

Above the cards, in small print, the bot also names the **worst player of the game**: the lowest rating across both teams. A player tracked on the server is named; for anyone else, only the champion is mentioned.

No rating or worst player in Arena and in co-op modes.

Under the alert, buttons:

- **Profile**: shows the player's profile (like `/profile`); with several players, one button named after each;
- **Details**: table of the 10 players in the game (KDA, damage), tracked players in bold;
- **DPM.LOL**: link to the player's page; with several players, it is under each profile.

The buttons keep working after the bot restarts.

![Details button](images/details.png){ width="520" }

## Ranks

The Solo/Duo and Flex ranks are tracked separately, and each one is only checked after a game in its queue. When one changes, a message follows the alert (the Flex rank is labelled: Gold II (Flex)):

- 📈 rank up within the same tier (Gold II → Gold I);
- 🏆 tier up (Gold I → Platinum IV), with an image banner;
- 📉 rank down, 💀 tier down, with a few words of support.

![Tier change](images/rang.png){ width="520" }

LP are compared cumulatively, so a division up does count as a gain (Gold II 90 LP → Gold I 10 LP = +20 LP). The LP kept for the session recap and the weekly leaderboard are the Solo/Duo ones; rank goals also use the Solo/Duo rank.

## Tilt alert

On the **4th loss in a row**, the bot posts a tilt alert ("someone take their keyboard away", "put the mouse down, go drink some water"…). Only once per streak: no new alert on the 5th, 6th…

![Tilt alert](images/tilt.png){ width="560" }

Remakes (under 4 minutes) are ignored: no alert, and they count neither for streaks nor for tilt.

Streaks and tilt only count ranked and normal games, like the leaderboard. ARAM, Arena and special modes still get their alerts, but leave streaks untouched.

## Session recap

When a player stops playing, the bot tells the story of their evening. A **session** is a run of games with less than **2 h** between the end of one and the start of the next. Two hours after the last game, the bot posts a recap, **even for a single game**:

- a one-sentence verdict, which depends on the **order** of wins and losses, not just the record:
  - a single game won ("one game, one win, bedtime"), a single game lost;
  - only wins, only losses;
  - **should have stopped**: the wins − losses balance, positive at some point, dropped by at least 3 (2 W then 4 L: "should have stopped after 2 games");
  - **comeback**: the balance climbed back by at least 3 from its lowest point, ending positive (3 L then 4 W);
  - positive record, even, negative;
  - from 8 games, a sentence about endurance instead;
- the sequence of games: champion played, underlined in green for a win, in red for a loss;
- the LP gained or lost in Ranked Solo/Duo, the time spent in game, the most played champion.

The verdict only talks about LP or the ladder when the whole session was ranked games.

![Session recap](images/session.png){ width="520" }

Like the leaderboard, the recap only counts ranked and normal games: an ARAM doesn't extend a session. A session that ended more than 12 h ago (bot down overnight, for example) gets no recap, and neither do games played before the feature was set up.

## Daily LP recap

Every night at **0:15**, the bot posts the LP gained or lost during the day (midnight to midnight, in the `BOTDIFF_TIMEZONE` time zone): one line per player, from the biggest gain to the biggest loss, with their wins and losses. The sentence at the top gives the server total.

- Only **Solo/Duo** ranked counts. Nothing is posted if nobody played it.
- Only games detected by the bot count. A player in placements, whose LP aren't known, isn't listed.
- `/settings` turns this recap off ([details](commands.md#settings)).

![Daily LP recap](images/daily_lp.png){ width="520" }

## Messages that change

Messages that come back often have dozens of phrasings each, in French and English, so you don't read the same sentence twice in a week. The tone is mocking, with memes and famous lines slipped into the messages:

- the game started and end-of-game announcements (one player or several in the same game);
- division and tier ups and downs;
- the tilt alert;
- the rank goal messages;
- the session recap verdicts;
- the daily LP recap comment (about fifteen).

The phrasing is **picked at random** for each message, excluding the most recent ones on the server (half of the list): two messages in a row are never identical, even for two different players. For example, two people who set their goal one after the other get two different comments, and in the daily check, two players in the same situation don't get the same sentence. Phrasings that talk about LP or climbing only come up after a ranked game (Solo/Duo or Flex), never in ARAM or Swiftplay; ARAM and Arena have their own extra phrasings. The texts live in `messages/<language>/<situation>.txt`, one phrasing per line: to add one, just add a line (rules and list of situations in [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md)). The draw is done by `VariantPicker` (`i18n.py`).

## Weekly leaderboard

The bot records the result of every detected game that counts for the leaderboard:

- **counted**: Ranked Solo/Duo and Flex, normals (Draft, Blind, Quickplay, Swiftplay);
- **not counted**: ARAM, Arena, special modes, remakes, `/test_alert`.

`/leaderboard` shows two rankings (top 3): most games played, and most wins (ties broken by win rate).

A week runs from **Monday 00:00 to Sunday 23:59**, in the `BOTDIFF_TIMEZONE` time zone (Paris by default). Every **Monday at 10:00**, the bot posts the past week's leaderboard in the alert channel, on servers where someone played.

Only games detected by the bot count. Removing a player deletes their results.

## Rank goals

Anyone can set themselves a Solo/Duo rank to reach (`/goal`, action "Set my goal"), up to Master, with an optional deadline. You first need to link your account with `/link`.

- **Distance**: computed in cumulative LP (one division = 100 LP). The number of wins left is estimated at about **20 LP per win**.
- **Progress**: starts from the rank when the goal was set; for an unranked player, from their first ranked game.
- **Daily check at 19:00** in the alert channel, without mentioning anyone: progress, LP gained or lost since the day before, countdown when the deadline is near, and a sentence. The tone changes with the situation: very close (less than a division), on track, still far, unranked, dropped below their starting rank, no ranked game for 3 days.
- **After a ranked game**: the linked member is mentioned when they reach their goal, and once when they get within a division.
- **Deadline passed**: the goal is announced as failed at the next check, then closed.

## Accounts linked to Discord members

An account can be linked to a Discord member (`/link`, which starts tracking it if needed, or `/add … member`). It's used to:

- run `/history`, `/profile` or `/goal` without typing anything: the bot uses your account;
- set yourself a rank goal (required);
- show who's who in `/list`.

The bot's messages mention members without notifying them, except the "goal reached" and "very close" alerts.

## Language

All the bot's messages (replies, errors, alerts, leaderboard, buttons) are in **English** or **French**. The language is set for the whole server:

- **Before the server is set up**, replies to slash commands follow the Discord language of the person using them: French for a French Discord, English otherwise.
- **The first `/setup_channel`** saves that language for the server: automatic alerts use it, and so do all replies from then on.
- **`/language`** changes it at any time.

A message doesn't tell the bot its author's language: as long as no language is saved, mentioning the bot (`@BotDiff`) gets a reply in both languages.

The **slash command descriptions** follow each member's Discord language: French for a French Discord, English otherwise. Discord doesn't allow setting them per server.

Command names (`/add`, `/history`…) are the same in both languages.

## Riot API limits

- Requests respect the key's rate limits (`RIOT_RATE_LIMITS`). If Riot still returns a 429 error, the bot waits for the requested delay (`Retry-After`).
- A player tracked on several Discord servers is only queried once per cycle.
- The number of tracked players per server is limited (`MAX_PLAYERS_PER_GUILD`, 25 by default), so that a single server can't use up the key's whole quota.
- Finished games never change: they are kept **on disk** (`cache.db`, next to the database) and never requested again, even after a restart. `/champion`, `/profile` and `/history` only ask Riot for games not seen yet. Riot IDs (kept one day), lolalytics averages (6 h) and Data Dragon icons are also kept on disk; the icons of every champion, item and summoner spell are downloaded in the background at startup (once per patch, ~11 MB).
- Each cycle asks whether each tracked player is **in a game** (1 request). Their last games are only requested again at the start of a game (Riot takes a few minutes to publish the previous one), right after a game (until it is published, 15 min at most), or otherwise at most every **10 minutes**. A player who isn't playing therefore costs 1 request per cycle instead of 2. A game that escaped detection (Spectator down, very short game) is announced at most 10 minutes later.
- With a development key (100 requests per 2 minutes), beyond 70 to 80 players who aren't playing, the limiter spreads out the requests and alerts arrive a bit later.
- The details of finished games are requested at the same time, not one after the other.
- Tracked players can be on different game servers (EUW, NA, KR…), even on a single Discord server. Each account's server is asked from Riot (1 request per account per day, kept on disk); an account that moves to another server is followed there the next day at the latest. If Riot doesn't give it, the bot uses `RIOT_PLATFORM` and asks again 10 minutes later.
- A **development** API key expires every 24 h. For permanent use, you need a personal or production key.

## Command and event log

On top of the regular logs, the bot writes one structured line per executed command and per notable event,
on the `botdiff.audit` logger:

```
CMD {"cmd":"goal set","src":"slash","status":"ok","ms":412,"guild_id":1,"guild":"My server","user_id":42,"user":"Alice","options":{"rank":"GOLD"}}
EVT {"type":"match_alert","match_id":"EUW1_123","guild_id":1,"players":"['Bob#EUW']"}
```

- `src`: always `slash` (`prefix` in logs from before version 2.0.0).
- Durations: `ms` is the total time seen by the user (from click to reply), `bot_ms` the processing by the bot (reply included), `discord_ms` the delay between the click and the bot receiving it.
- `status`: `ok`, `user_error` (error explained to the user, account not found included; `error` holds the message key) or `error` (bug, details are also in the `ERROR` logs).
- Events: `match_alert` (game alert sent), `live_alert` (game started alert sent), `weekly_recap` (weekly leaderboard), `goal_reminder` (goal check), `daily_lp` (daily LP recap), `session_recap` (session recap), `riot_id_changed` (a tracked player's name or tag changed).

Every minute, a `RIOT {json}` line sums up Riot API usage since the previous one:

```
RIOT {"window_s":60,"requests":42,"status":{"200":40,"404":2},"endpoints":{"match-v5 match":{"n":12,"errors":0,"avg_ms":180}},"app_limit":"20:1,100:120","app_count":"3:1,45:120","method":{},"limiter_wait_s":0.0,"retry_after_s":0,"rate_limited":{},"local_limits":"20:1,100:120"}
```

- `app_limit` / `app_count`: key quotas and usage returned by Riot (`X-App-Rate-Limit*` headers), per "requests:seconds" window.
- `status`: response codes (`429`: quota exceeded, `401`/`403`: invalid or expired key, `0`: network error).
- `limiter_wait_s`: time spent waiting for the local limiter, `rate_limited`: 429s by type (`application`, `method`, `service`).
- `cache_saved`: Riot requests avoided thanks to the caches; `cache_by` breaks them down: `match_memory` / `match_disk` (game already known, in memory or on disk), `match_shared` (same game requested at the same time), `account` (Riot ID already looked up), `recent` (game list, rank or profile reused by a command).

Every 10 minutes (and one minute after startup), a `STORAGE {json}` line gives the disk space used by the bot, in bytes: each SQLite database with its WAL files, each folder of the data directory, and the space of the disk that holds it.

```
STORAGE {"files":{"botdiff.db":1048576,"cache.db":52428800,"cache/":5242880},"disk_total":42949672960,"disk_free":21474836480}
```

These lines are used to monitor the bot's activity (command history, errors, response times) from a monitoring tool.
