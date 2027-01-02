# How it works

What the bot does on its own, once the alert channel is chosen with `/setup_channel`.

## Game tracking

Every **2 minutes**, the bot checks whether the tracked players have started or finished a game. Games played before a player was added don't get an alert.

If a player changes their name, tracking goes on: the new name is picked up the next day at the latest.

## Under the player's name

A player's alerts (games, ranks, tilt, session, goals) carry their Riot ID and LoL profile icon. This needs the "Manage Webhooks" permission; without it, they are sent under the bot's name.

## Game started alert

When a tracked player starts a game, the bot announces it with their champion, rank and current streak. If several tracked players are in the same game, there's only one alert.

No alert for custom games, the practice tool and tutorials. [`/settings`](commands.md#settings) can turn it off.

![Game started alert](images/live.png){ width="560" }

## Predictions

Two buttons under the game started alert let you vote: **Win** or **Lose** (**Blue** or **Red** if the tracked players face each other). One vote per person and per game, until the game ends. The end-of-game alert says who voted what, and who was right.

A right call earns **1 point**, or **2** if the majority was wrong. Nothing is staked: a wrong call costs nothing. Remakes and Arena don't count, nor do ARAM: Mayhem and League Classic, whose results Riot hides (no end-of-game alert either), and a member linked to their account can't vote on their own game.

`/pronos` shows the server's ranking. [`/settings`](commands.md#settings) turns predictions off.

## End-of-game alert

At the end of each game, the bot posts a sentence, more or less mocking depending on the performance, and one card per tracked player: result, place among the 10 players, best multikill, KDA, rating, CS, damage, vision, items and, in ranked, LP gained or lost. At the bottom of the card: the opponent in the same position.

![End-of-game alert](images/alerte.png){ width="560" }

**The rating out of 10** is inspired by the DPM Score: KDA, farm, gold, damage, vision, matchup against the direct opponent and objectives. Damage and vision are judged against the game length, and junglers have their own scale (early clear, scuttle crabs). In ARAM, it compares the player with their team. An average player is around 5. The **place** (1st to 10th) is the ranking of these ratings, both teams included. If the worst player of the game is tracked on the server, the bot teases them.

No rating or place in Arena or co-op modes. Remakes are ignored everywhere.

Under the alert, buttons open the player's **profile**, the **details** of the 10 players and their **DPM.LOL** page.

![Details button](images/details.png){ width="520" }

A pentakill gets an animated card.

![Pentakill](images/penta.webp){ width="560" loading="lazy" }

## Ranks

The bot announces every division gained or lost, in Solo/Duo and Flex. A tier change gets an animated banner.

![Tier change](images/rang.webp){ width="520" loading="lazy" }

### New season

When Riot resets the ranks, it isn't a demotion: no alert, no LP lost, and the `/profile` graph and the goals start again from the new rank. The bot keeps everyone's final rank, in Solo/Duo and Flex.

## Tilt alert

On the **4th loss in a row**, the game alert opens with a tilt animation, only once per streak. Only ranked and normal games count for streaks.

![Tilt alert](images/tilt.webp){ width="560" loading="lazy" }

## Live panel

[`/setup_panel`](commands.md#setup_panel-live-panel) posts a message that the bot updates **every 2 minutes**: who is in game (champion, queue, since when), and the server's **Solo/Duo** ranking with the LP gained or lost today.

## Session recap

Two hours after a player's last ranked or normal game, the bot sums up their session: games, LP, time played and a verdict ("should have stopped", comeback…).

![Session recap](images/session.png){ width="520" }

## Daily LP recap

Every night at **0:15**, the bot posts the LP each player gained or lost during the day, in **Solo/Duo**. [`/settings`](commands.md#settings) can turn it off.

![Daily LP recap](images/daily_lp.png){ width="520" }

## Weekly leaderboard

Every **Monday at 10:00**, the bot posts last week's leaderboard: most games played and most wins. `/leaderboard` shows it at any time.

Only ranked and normal games count, from the moment the player is tracked.

![Weekly podium](images/podium.webp){ width="560" loading="lazy" }

## Rank goals

With `/goal`, anyone can set themselves a Solo/Duo rank to reach, up to Master, with or without a deadline. Link your account with `/add` first. A goal reached gets its own animation, which replaces the promotion alert.

Every day at **19:00**, the bot posts everyone's progress. It mentions players when they get close to their goal and when they reach it.

![Goal reached](images/goal_reached.webp){ width="520" loading="lazy" }

## Accounts linked to Discord members

Under the reply to `/add`, anyone can click "That's my account" to link their account. This lets you:

- run `/history`, `/profile` or `/champion` without typing your name;
- set a rank goal;
- see who is who in `/list`;
- be named by your Discord @, instead of your LoL name, in alerts.

Except for goals, the bot doesn't notify anyone.

## Language

The bot speaks **English** or **French**. On the first `/setup_channel`, it picks the Discord language of the person running the command; `/language` then changes it for the whole server.

Command descriptions follow each member's Discord language.
