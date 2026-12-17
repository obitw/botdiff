---
hide:
  - navigation
---

<p align="center" markdown>![](images/avatar.png){ width="128" }</p>

# BotDiff { style="text-align:center" }

<p align="center"><strong>The Discord bot that follows your friends' League of Legends games.</strong></p>

<p align="center" markdown>
[:fontawesome-brands-discord: Add BotDiff to my server](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands){ .md-button .md-button--primary }
[See the commands](commands.md){ .md-button }
</p>

BotDiff tells you when a player starts a game, then, at the end of every game, posts an alert in a channel of your server: champion, KDA, CS, damage, items and LP gained or lost. It announces rank ups and rank downs, win and lose streaks, spots tilts, tells the story of everyone's session when they stop playing, keeps a weekly leaderboard and tracks rank goals.

<p align="center" markdown>![End-of-game alert](images/alerte.png){ width="560" }</p>

## What BotDiff does

<div class="grid" markdown>

<figure markdown>
![Game started alert](images/live.png)
<figcaption>Alert when a friend starts a game</figcaption>
</figure>

<figure markdown>
![/champion](images/champion.png)
<figcaption><code>/champion</code>: your stats on a champion against your rank</figcaption>
</figure>

<figure markdown>
![Player profile](images/profile.png)
<figcaption><code>/profile</code>: ranks, averages, favorite champions</figcaption>
</figure>

<figure markdown>
![Match history](images/history.png)
<figcaption><code>/history</code>: the last 5 games</figcaption>
</figure>

<figure markdown>
![Weekly leaderboard](images/leaderboard.png)
<figcaption><code>/leaderboard</code>: this week's leaderboard</figcaption>
</figure>

<figure markdown>
![Rank goals](images/goals.png)
<figcaption><code>/goal</code>: set yourself a rank goal</figcaption>
</figure>

<figure markdown>
![Rank change](images/rang.png)
<figcaption>Rank change announcements</figcaption>
</figure>

<figure markdown>
![Session recap](images/session.png)
<figcaption>Session recap when a player stops</figcaption>
</figure>

<figure markdown>
![Tilt alert](images/tilt.png)
<figcaption>Tilt alert after a bad streak</figcaption>
</figure>

<figure markdown>
![Game details](images/details.png)
<figcaption>📊 Details button under every alert</figcaption>
</figure>

</div>

The bot speaks English or French: it picks the Discord language of the person who runs `/setup_channel`, and `/language` changes it at any time.

## Get started in 3 steps

1. [**Invite BotDiff**](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) to your server (you need the "Manage Server" permission).
2. In the channel where you want the alerts, type **`/setup_channel`**.
3. Add each player to follow with **`/add`**, for example `/add riot_id:Faker tag:T1`.

That's it: the next game finished by a tracked player will show up in the channel. Lost? Type **`/help`**.

!!! warning "Private channel: add the BotDiff role"
    If the alert channel is private (padlock next to its name), add the **BotDiff** role to its members:
    *Edit Channel → Permissions → Add members or roles → BotDiff*, with "View Channel",
    "Send Messages", "Embed Links" and "Attach Files".
    Without it, `/` commands still reply (Discord shows them without checking the bot's access),
    but alerts and `$` commands never arrive. To check: type `$list` in the channel, the bot should reply.

!!! tip "Slash or `$`, your choice"
    Every command works as a slash command (`/history`) or with the `$` prefix, like Mudae (`$history Faker#T1`).
    The bot speaks English or French: `/language`.

<p align="center" markdown>
[:fontawesome-brands-discord: Add BotDiff to my server](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands){ .md-button .md-button--primary }
</p>

## Learn more

- [**Commands**](commands.md): every command in detail, and how to write the arguments with `$`.
- [**How it works**](how-it-works.md): alerts, ranks, tilt, session recap, leaderboard, goals.
- [**Host the bot**](installation.md): run your own BotDiff instance with Docker, if you'd rather not use the public bot.
