# How it works

What the bot does on its own, once the alert channel is chosen with `/setup_channel`.

## Game tracking

Every **2 minutes**, the bot checks whether the tracked players have started or finished a game. Games played before a player was added don't get an alert.

If a player changes their name, tracking goes on: the new name is picked up the next day at the latest.

## Game started alert

When a tracked player starts a game, the bot announces it with their champion, rank and current streak. If several tracked players are in the same game, there's only one alert.

No alert for custom games, the practice tool and tutorials. [`/settings`](commands.md#settings) can turn it off.

![Game started alert](images/live.png){ width="560" }

## End-of-game alert

At the end of each game, the bot posts a sentence, more or less mocking depending on the performance, and one card per tracked player: result, KDA, rating, CS, damage, vision, items and, in ranked, LP gained or lost. The message replies to the game started alert of the same game.

![End-of-game alert](images/alerte.png){ width="560" }

**The rating out of 10** is inspired by the DPM Score: KDA, farm, gold, damage, vision, matchup against the direct opponent and objectives. In ARAM, it compares the player with their team. An average player is around 5. If the worst player of the game is tracked on the server, the bot teases them.

No rating in Arena or co-op modes. Remakes are ignored everywhere.

Under the alert, buttons open the player's **profile**, the **details** of the 10 players and their **DPM.LOL** page.

![Details button](images/details.png){ width="520" }

## Clips

When a tracked player gets a **triple, quadra or penta kill** on Summoner's Rift, the bot replies to the alert with a video of the play, a few minutes later. One clip per game: the biggest multi-kill.

It isn't a recording but a **3D reconstruction**. The kills, their timing, their position and the damage come from Riot; the movements between two kills are made up.

[`/settings`](commands.md#settings) turns them off. On your own instance, they have to be [enabled](installation.md#clips).

## Ranks

The bot announces every division gained or lost, in Solo/Duo and Flex. A tier change gets a banner.

![Tier change](images/rang.png){ width="520" }

## Tilt alert

On the **4th loss in a row**, the bot posts a tilt alert, only once per streak. Only ranked and normal games count for streaks.

![Tilt alert](images/tilt.png){ width="560" }

## Session recap

Two hours after a player's last ranked or normal game, the bot sums up their session: games, LP, time played and a verdict ("should have stopped", comeback…).

![Session recap](images/session.png){ width="520" }

## Daily LP recap

Every night at **0:15**, the bot posts the LP each player gained or lost during the day, in **Solo/Duo**. [`/settings`](commands.md#settings) can turn it off.

![Daily LP recap](images/daily_lp.png){ width="520" }

## Weekly leaderboard

Every **Monday at 10:00**, the bot posts last week's leaderboard: most games played and most wins. `/leaderboard` shows it at any time.

Only ranked and normal games count, from the moment the player is tracked.

## Rank goals

With `/goal`, anyone can set themselves a Solo/Duo rank to reach, up to Master, with or without a deadline. Link your account with `/link` first.

Every day at **19:00**, the bot posts everyone's progress. It mentions players when they get close to their goal and when they reach it.

## Accounts linked to Discord members

Linking an account to a member with `/link` lets you:

- run `/history`, `/profile` or `/champion` without typing your name;
- set a rank goal;
- see who is who in `/list`.

Except for goals, the bot doesn't notify anyone.

## Language

The bot speaks **English** or **French**. On the first `/setup_channel`, it picks the Discord language of the person running the command; `/language` then changes it for the whole server.

Command descriptions follow each member's Discord language.
