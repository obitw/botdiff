---
template: home.html
hide:
  - navigation
  - toc
home:
  title:
    - Your friends feed.
    - The whole server knows.
  lead: >-
    BotDiff follows your friends' League of Legends games and tells your Discord server everything:
    wins, promotions, and above all the 1/11 Yasuos.
  invite: Add to Discord
  commands: See the commands
  note: Free and open source, in English and French.
  demo:
    label: Example of BotDiff messages in a Discord channel
    channel: lol-alerts
    start:
      time: Today at 21:12
      text: "🎮 <b>Tobi#EUW</b> started a game. LP doesn't farm itself."
      title: "🎮 Game in progress"
      line: "🔹 <b>Tobi#EUW</b> — Yasuo • Silver I"
      footer: "Ranked Solo/Duo"
    end:
      time: Today at 21:40
      text: "💀 <b>Tobi#EUW</b> gave everything. Mostly gold."
      title: "💀 Yasuo — Defeat"
      lines:
        - "📉 <b>−18 LP</b> • Silver I (70 LP)"
        - "🥶 4-game losing streak"
        - "<b>1 / 11 / 3</b> (0.36 KDA)"
        - "CS 142 (5.4/min) • 9,800 damage • 👁️ 9"
      footer: "Ranked Solo/Duo • 26m 10s"
    tilt:
      time: Today at 21:40
      text: "🚨 4 losses in a row: <b>Tobi#EUW</b>, the ranked queue says go to bed 😴"
  features_title: Everything your server needs to judge
  features:
    - - title: An alert for every game
        text: Champion, KDA, CS, damage, items and LP. Friends who played together share one alert.
        image: alerte
        alt: End-of-game alert for two players who won together
      - title: Promotions and demotions
        text: The climb gets its moment. So does the fall.
        image: rang
        alt: Announcement of a move from Gold I to Platinum IV
      - title: The session recap
        text: When a player stops, BotDiff tells how the evening went.
        image: session
        alt: "Session recap: 2 wins, 4 losses"
      - title: The whole game in one click
        text: The 📊 Details button, under every alert, shows all ten players.
        image: details
        alt: Champions, KDA and damage of the ten players in a game
      - title: The daily LP recap
        text: Every night, who gained LP and who gave them away.
        image: daily_lp
        alt: LP gained and lost during the day by four players
    - - title: The weekly leaderboard
        text: Who played the most, who won the most, and who should have stopped.
        image: leaderboard
        alt: Weekly leaderboard, by games and by wins
      - title: Rank goals
        text: Everyone announces a target with /goal, and the server follows the progress.
        image: goals
        alt: Progress of three players towards their rank goal
      - title: Your stats against your rank
        text: /champion compares your games with the average of players at your level.
        image: champion
        alt: Stats on Ahri compared with the average for the rank
      - title: Two players face to face
        text: /compare settles the argument, with numbers.
        image: compare
        alt: Two players compared on seven points
      - title: The latest games
        text: /history shows a player's last five games.
        image: history
        alt: A player's last five games
---

## Get started in 3 steps

1. [**Invite BotDiff**](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) to your server (you need the "Manage Server" permission).
2. In the channel where you want the alerts, type **`/setup_channel`**.
3. Add each player to follow with **`/add`**, for example `/add riot_id:Hide on bush tag:KR1`.

That's it: the next game finished by a tracked player will show up in the channel. To see right away what an alert looks like, type **`/test_alert`**. Lost? Type **`/help`**.

!!! warning "Private channel: add the BotDiff role"
    If the alert channel is private (padlock next to its name), add the **BotDiff** role to its members:
    *Edit Channel → Permissions → Add members or roles → BotDiff*, with "View Channel",
    "Send Messages", "Embed Links" and "Attach Files".
    Without it, `/` commands still reply (Discord shows them without checking the bot's access),
    but alerts never arrive. To check: run `/setup_channel` again in the channel, the bot says if a permission is missing.

## Frequently asked questions

??? question "Is it free?"
    Yes. The [source code](https://github.com/obitw/botdiff) is public too, and you can [host the bot yourself](installation.md).

??? question "Which permissions does it ask for?"
    View channels, send messages, embed links, attach files and use slash commands. It doesn't ask to be an administrator.

??? question "Can I stop everyone from adding players?"
    Yes: `/settings` restricts `/add` and `/remove` to the people who manage the server. It also turns off the alert sent when a game starts.

??? question "Which language does the bot speak?"
    English or French: it picks the Discord language of the person who runs `/setup_channel`, and `/language` changes it at any time.

??? question "How do I stop following a player?"
    With `/remove`. The player's games and goal on your server are deleted from the bot's database.

## Learn more

- [**Commands**](commands.md): every command in detail.
- [**How it works**](how-it-works.md): alerts, ranks, tilt, session recap, leaderboard, goals.
- [**Host the bot**](installation.md): run your own BotDiff instance with Docker, if you'd rather not use the public bot.
