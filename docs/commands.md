# Commands

Type `/` in Discord: it suggests the commands and their parameters. The ones in `[brackets]` are optional.

A Riot ID is a name and a tag: `Faker#T1`. For a player who is **already tracked**, the tag is optional.

## Overview

| Command | What it does | Who can use it |
| --- | --- | --- |
| `/help` | Help and list of commands | everyone |
| `/add` | Track a player and link their account | everyone ([can be restricted](#settings)) |
| `/remove` | Stop tracking a player | everyone ([can be restricted](#settings)) |
| `/list` | List the tracked players | everyone |
| `/unlink` | Unlink an account from its member | the linked member, or a manager |
| `/history` | Last 5 games | everyone |
| `/profile` | Ranks, LP graph, averages, favorite champions | everyone |
| `/champion` | Your stats on a champion against the average at your rank | everyone |
| `/compare` | Two players face to face | everyone |
| `/leaderboard` | This week's leaderboard | everyone |
| `/recap` | The server's 2026 in pictures | everyone |
| `/goal` | Rank goals | see [Rank goals](#rank-goals) |
| `/pronos` | Prediction ranking | everyone |
| `/setup_channel` | Choose the alert channel | managers |
| `/setup_panel` | Post a live panel: who is in game, and the ranking | managers |
| `/language` | Bot language on the server | managers |
| `/settings` | See or change the server's settings | managers |
| `/test_alert` | See what an alert looks like | managers |

"Managers": members with the **Manage Server** permission.

## Tracked players

### `/add` — track a player and link their account

```
/add riot_id:Faker tag:T1 [member:@Someone]
```

Their next games will be announced in the alert channel. Each server can track up to **25 players**.

![/add](images/add.png){ width="420" }

**Link your account**: click "That's my account". You then no longer need to type your name in the other commands. A member can have several accounts.

**Later on**: the button stays under the message. If you can't find it, run `/add` again with the same name.

**Link someone else**: fill in `member`. This requires the "Manage Server" permission.

### `/remove` — stop tracking a player

```
/remove riot_id:Faker [tag:T1]
```

Also deletes their results from the leaderboard.

### `/list` — tracked players

![/list](images/list.png){ width="340" }

### `/unlink` — unlink an account

```
/unlink riot_id:Faker [tag:T1]
```

The player stays tracked.

## Stats

Without a name, these commands use **your linked account**. They also work for a player who isn't tracked, as long as you give their tag.

### `/history` — last 5 games

```
/history [riot_id:Faker] [tag:T1]
```

![/history](images/history.png){ width="420" }

### `/profile` — full profile

```
/profile [riot_id:Faker] [tag:T1]
```

Ranks, averages over the last 10 games and most played champions. For a ranked player, the card also shows their Solo/Duo LP graph. Before tracking began, it is estimated from the last 30 ranked games and drawn dotted.

![/profile](images/profile.png){ width="520" }

### `/champion` — your stats against the average at your rank

```
/champion champion:Ahri [riot_id:Faker] [tag:T1] [rank:Gold]
```

Compares your games on this champion, among your last 20 Ranked Solo/Duo games, with the averages from [lolalytics](https://lolalytics.com). `rank` lets you pick a rank other than yours.

![/champion](images/champion.png){ width="520" }

### `/compare` — two players face to face

```
/compare opponent:Faker#T1 [riot_id:Caps#EUW]
```

Compares both players' rank and stats, over the ranked and normal games among their last 20.

![/compare](images/compare.png){ width="520" }

### `/leaderboard` — this week's leaderboard

```
/leaderboard [week:This week|Last week]
```

See [what counts](how-it-works.md#weekly-leaderboard).

![/leaderboard](images/leaderboard.png){ width="520" }

### `/recap` — the server's year

Games, win rate, playtime, pentas, awards and final ranks for 2026, for everyone tracked on the server. Ranked and normal games count, even those played before the player was added.

The bot fetches the games from Riot at night, so the recap takes a few nights to be ready. Until then, the command shows the progress.

![/recap](images/recap.png){ width="520" }

### `/pronos` — prediction ranking

The server's top ten: points, success rate and best streak. See [predictions](how-it-works.md#predictions).

## Rank goals

```
/goal action:Set my goal rank:Gold [division:II] [deadline:31/12/2026]
/goal action:See a goal [riot_id:Faker]
/goal action:Whole server
/goal action:Give up my goal
```

**Link your account** with [`/add`](#add-track-a-player-and-link-their-account) first. Ranks go from Iron to Master; without a division, it's IV. The deadline is written day first. A new goal replaces the old one.

Everyone can see the goals. A manager can also set or remove another member's goal. See [the daily check](how-it-works.md#rank-goals).

![/goal](images/goals.png){ width="460" }

## Administration (managers)

### `/setup_channel` — alert channel

Run it **in the channel** that should receive the alerts. Without a channel, the bot doesn't track anyone. If it lacks a permission, it says which one.

!!! warning "Private channel: add the BotDiff role"
    In *Edit Channel → Permissions*, add the **BotDiff** role, with "View Channel",
    "Send Messages", "Embed Links", "Attach Files" and "Manage Webhooks".
    Without it, commands reply but alerts never arrive.

### `/setup_panel` — live panel

```
/setup_panel [channel:#ranking] [action:Remove the panel]
```

Posts the [live panel](how-it-works.md#live-panel) in this channel, or in the one you choose. One panel per server: running it again moves it.

If the message is deleted, the bot posts it again. To get rid of it, use `action:Remove the panel`.

### `/language` — bot language

```
/language language:English
```

English or French, for the whole server.

### `/settings` — server settings { #settings }

Without parameters, shows the settings.

```
/settings setting:Game started alerts value:Off
```

| Setting | Default | Effect |
| --- | --- | --- |
| Only managers can add and remove players | off | Only managers can add or remove players |
| Daily LP recap | on | Posts the [LP recap](how-it-works.md#daily-lp-recap) every night |
| Game started alerts | on | Announces games as they start |
| Win or lose predictions | on | Adds the vote buttons under these alerts |

### `/test_alert` — preview an alert

```
/test_alert [riot_id:Faker] [tag:T1] [alert:Pentakill]
```

Simulates any alert: win, defeat, pentakill, game started, promotion, demotion, goal, tilt, recaps, leaderboard…

Without a player, the example is made up. With a player, "End of game" and "Session recap" use their last game or session; the other alerts are made up, under their name. Nothing counts in the leaderboard.
