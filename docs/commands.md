# Commands

Type `/` in Discord: it suggests the commands and fills in the parameters one by one.

A Riot ID is a name and a tag (`Faker#T1`), in two parameters (`riot_id:Faker tag:T1`) or in a single one (`riot_id:Faker#T1`). For a player who is **already tracked**, the tag is optional: the bot finds it. If several tracked players share the same name, it asks you to be more specific.

## Overview

| Command | What it does | Who can use it |
| --- | --- | --- |
| `/help` | How the bot works and list of commands | everyone |
| `/add` | Track a player | everyone ([can be restricted](#settings)) |
| `/remove` | Stop tracking a player | everyone ([can be restricted](#settings)) |
| `/list` | List the tracked players | everyone |
| `/link` | Link an account to a Discord member | everyone (to themselves) |
| `/unlink` | Remove that link | the linked member, or a manager |
| `/history` | Last 5 games | everyone |
| `/profile` | Ranks, LP graph, averages, favorite champions | everyone |
| `/champion` | Your stats on a champion against the average at your rank | everyone |
| `/compare` | Two players face to face | everyone |
| `/leaderboard` | This week's leaderboard | everyone |
| `/goal` | Rank goals: set, show, whole server, give up | see [Rank goals](#rank-goals) |
| `/setup_channel` | Choose the alert channel | managers |
| `/language` | Bot language on the server | managers |
| `/settings` | See or change the server's settings | managers |
| `/test_alert` | Preview an alert (end of game or session recap) | managers |

"Managers": members with the **Manage Server** permission. These permissions can be changed in *Server Settings → Integrations → BotDiff*.

## `/help` — help

```
/help
```

What the bot does, how to get started, the list of commands, a link to this documentation and a button to vote for the bot on Top.gg. Works for everyone, in private messages too, even before the server is set up. Only you see the reply.

Mentioning the bot on its own (`@BotDiff`) also works: it points you to `/help`.

## Managing tracked players

### `/add` — track a player

```
/add riot_id:Faker tag:T1 [member:@Someone]
```

The bot checks that the account exists at Riot, then adds it to this server's tracking. With a member, the account is also linked to them (see `/link`). The tag (separate, or in `Faker#T1`) is required here, since the player isn't tracked yet. Upper or lower case doesn't matter: the bot uses the exact name given by Riot.

Each server can track up to **25 players** (limit set by whoever hosts the bot, see [Installation](installation.md#configuration-env)). Beyond that, remove one with `/remove` first.

From then on, every game this player finishes triggers an alert in the channel chosen with `/setup_channel`. Games played **before** the player was added are not fetched.

### `/remove` — stop tracking a player

```
/remove riot_id:Faker [tag:T1]
```

Removes the player from tracking **and deletes their results** from the leaderboard. Their LP graph is deleted too, unless another server still tracks them.

### `/list` — tracked players

```
/list
```

Shows the players tracked on the server, with the Discord member linked to each one.

![/list](images/list.png){ width="340" }

### `/link` — link an account to a Discord member

```
/link riot_id:Faker [tag:T1] [member:@Someone]
```

Not tracked yet? The account is added at the same time, with the same rules as `/add` (tag required, player limit, server settings). No need to run `/add` first.

A linked account lets you use `/history` and `/profile` without typing anything. Rules:

- anyone can link an account **to themselves**;
- linking an account to **someone else**, or taking over an account already linked to another member, requires "Manage Server";
- a member can have several accounts, an account has only one member per server.

The bot's messages mention members without notifying them.

### `/unlink` — remove the link

```
/unlink riot_id:Faker [tag:T1]
```

Allowed for the linked member themselves, or for a manager.

## Looking things up

### `/history` — last 5 games

```
/history [riot_id:Faker] [tag:T1]
```

For each game: result, champion, KDA, [rating out of 10](how-it-works.md#end-of-game-alert), queue and duration. Button to DPM.LOL.

![/history](images/history.png){ width="420" }

Without a name, the command uses **your linked account** (if you have several, you need to say which one). It also works for players who aren't tracked, as long as you give the tag.

### `/profile` — full profile

```
/profile [riot_id:Faker] [tag:T1]
```

Level, Solo/Duo and Flex rank (LP, wins, losses, win rate), averages over the last 10 games (KDA, CS/min, damage) and icons of the 3 most played champions. Same rules as `/history` for the name.

For a player **tracked on the server**, the card also shows their LP: gains or losses over 30 and 7 days, peak, and the **LP graph**. Each dashed line is a tier, and the line takes the color of the tier it goes through. Ranked games are evenly spaced, however much time passed between them.

- Riot only gives the current rank, not the past: the graph starts when the bot begins tracking the player, and grows after each ranked game. Until there are 30 days of history, the change is counted from the first point.
- It's the Solo/Duo graph; Flex has no graph.
- The **peak** is the highest rank the bot has seen, not necessarily the season's.

![/profile](images/profile.png){ width="520" }

### `/champion` — your stats on a champion against the average at your rank

```
/champion champion:Ahri [riot_id:Faker] [tag:T1] [rank:Gold]
```

Compares your per-game averages on the champion with those of players at your Solo/Duo rank, in the role where you play it the most. The averages come from [lolalytics](https://lolalytics.com) (current patch, Solo/Duo).

- **Your games**: those on this champion among your **last 20 Ranked Solo/Duo games** (remakes don't count).
- **Compared stats**: KDA, kills, deaths, assists, CS, damage to champions, gold. The bar starts from the average: green if you do better, red if you do worse, white within 5% (for deaths, lower is better).
- **Choosing the rank**: `rank` compares you with another rank, from Iron to Challenger.
- **Unranked**: without a chosen rank, compared with all ranks.
- No vision: lolalytics doesn't provide it.
- Type the champion name however you like: `wukong`, `leesin`, `Lee Sin`, or just the beginning if it's unambiguous (`lee`).

If lolalytics can't be reached or changes its page, the command says so instead of showing wrong numbers.

![/champion](images/champion.png){ width="520" }

### `/compare` — two players face to face

```
/compare opponent:Faker#T1 [riot_id:Caps#EUW]
```

Compares two players on seven points: Solo/Duo rank, winrate, KDA, CS/min, damage, vision and [average rating](how-it-works.md#end-of-game-alert). The bot gives its verdict, with a card: their **most played champions**, the final score, and a bar for each stat. The better value is in green, and the bar leans towards that player.

- Without `riot_id`, it's **your linked account** against the opponent.
- The tag goes in the name (`Faker#T1`). It is optional for a tracked player whose name is unique on the server.
- **Games counted**: ranked and normal games among each player's **last 20 games**. No ARAM, Arena or remakes.
- If they played against each other in those games, the score of their encounters is shown.

![/compare](images/compare.png){ width="520" }

### `/leaderboard` — this week's leaderboard

```
/leaderboard [week:This week|Last week]
```

Two rankings: most games played, and most wins (ties broken by win rate). Details in [How it works](how-it-works.md#weekly-leaderboard).

![/leaderboard](images/leaderboard.png){ width="520" }

## Rank goals

A single command, `/goal`, so as not to clutter Discord's command list. Its first parameter, **action**, is suggested by Discord:

| Action | What it does | Who |
| --- | --- | --- |
| Set my goal | Set yourself a rank goal | yourself (managers: any linked account) |
| See a goal | Where you stand on your goal | everyone |
| Whole server | All the goals on the server | everyone |
| Give up my goal | Give up your goal | yourself (managers: any linked account) |

You first need to **link your account** with `/link`. How it works (daily check, alerts) is explained in [How it works](how-it-works.md#rank-goals).

### Set my goal

```
/goal action:Set my goal rank:Gold [division:II] [deadline:31/12/2026] [riot_id:Faker] [tag:T1]
```

- **Rank**: from Iron to Master. **Division**: IV by default.
- Optional **deadline**: `31/12`, `31/12/2026` or `2026-12-31` (day first).
- Without a name, the goal is for your linked account (if you have several, say which one). A manager can set the goal of any account, as long as it's linked to a member.
- Refused if the player has already reached that rank. A new goal replaces the old one.
- The bot comments on the goal, more and more mocking as the distance grows: formality (less than a division), reasonable, ambitious, "hope springs eternal", crazy, delusional (Iron → Master). An unranked player aiming for Diamond or higher gets called crazy, and an impossible deadline (more than 8 wins a day) has its own comment. Dozens of phrasings per level.

### See a goal

```
/goal action:See a goal [riot_id:Faker] [tag:T1]
```

Current rank, progress, deadline, and a sentence from the bot about what's next.

### Give up my goal

```
/goal action:Give up my goal [riot_id:Faker] [tag:T1]
```

Same rights as for setting a goal.

### Whole server

```
/goal action:Whole server
```

The goals in progress on the server, with everyone's progress.

![/goals](images/goals.png){ width="460" }

## Administration (managers)

### `/setup_channel` — alert channel

```
/setup_channel
```

Run it **in the channel** that should receive the game alerts, rank changes and the Monday recap. Without a channel set up, the bot doesn't track anyone on the server.
The bot checks that it can post in the channel: if a permission is missing, it refuses and says which one.

The first time, the bot also saves the server's language: French if your Discord is in French, English otherwise. `/language` changes it.

!!! warning "Private channel: add the BotDiff role"
    If the alert channel is private (padlock next to its name), add the **BotDiff** role to its members:
    *Edit Channel → Permissions → Add members or roles → BotDiff*, with "View Channel",
    "Send Messages", "Embed Links" and "Attach Files".
    Without it, `/` commands still reply (Discord shows them without checking the bot's access),
    but alerts never arrive. To check: run `/setup_channel` again in the channel, the bot says if a permission is missing.

### `/language` — bot language

```
/language language:English
```

Switches all the bot's messages to English or French, for the whole server. Without this command, the server's language is the one saved by the first `/setup_channel` ([details](how-it-works.md#language)). The slash command descriptions follow each member's Discord language.

### `/settings` — server settings { #settings }

```
/settings                                   → show the settings
/settings setting:Only managers can add and remove players value:On
```

| Setting | Default | Effect |
| --- | --- | --- |
| Only managers can add and remove players | off | `/add` and `/remove` require the "Manage Server" permission, and so does `/link` for an account that isn't tracked yet. Useful on a large server |
| Daily LP recap | on | Off: no more [LP recap](how-it-works.md#daily-lp-recap) posted after midnight |
| Game started alerts | on | Off: no more alert when a player starts a game. End-of-game alerts and the rest don't change |

### `/test_alert` — preview an alert

```
/test_alert [riot_id:Faker] [tag:T1] [alert:End of game|Session recap]
```

Without a player, the bot posts an **example** with a made-up player and game: handy to see right away what an alert looks like. If the player has no recent game, the bot says so and shows the example too. The tag is optional if the player is tracked.

- **End of game** (default): posts the alert for the player's last game, as if it had just ended. Doesn't count in the leaderboard.
- **Session recap**: posts the recap of the player's last session, based on their last 10 games at Riot, even if it isn't over. Without LP (the bot only knows them for games it tracked), and without changing the real recap.
