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
  alert:
    avatar: tobi
    player: Tobi#EUW
    time: Today at 21:40
    text: "💀 <b>Tobi</b> gave everything. Mostly gold."
    alt: "Yasuo, defeat, 1 / 11 / 3, −18 LP, 4-game losing streak"
  games:
    title: Every game ends up in the channel
    label: Example of BotDiff messages in a Discord channel
    channel: lol-alerts
    points:
      - title: A game starts
        text: The server votes Win or Lose. A right call earns 1 point, 2 if the majority was wrong.
      - title: A game ends
        text: KDA, rating, items, LP and lane opponent. One button opens the stats of all ten players.
      - title: The losses pile up
        text: The tilt alert goes out on its own. Everyone sees it.
    start:
      avatar: tobi
      player: Tobi#EUW
      time: Today at 21:12
      text: "🎮 <b>Tobi</b> started a game. LP doesn't farm itself."
      alt: "Yasuo, Silver I, 3-game losing streak"
      win: Win
      lose: Lose
    end:
      avatar: kaelis
      player: Kaelis#EUW
      time: Today at 21:31
      text: "🏆 <b>Kaelis</b> won. Free LP."
      alt: "Ahri, victory, 11 / 3 / 9, +41 LP, 4-game winning streak"
    tilt:
      avatar: tobi
      player: Tobi#EUW
      time: Today at 21:40
      text: "🚨 4 losses in a row. <b>Tobi</b> is fully mental boomed."
      alt: "Animation: four losses stack up, the screen shatters, TILT"
  rank:
    title: The climb gets its moment
    text: So does the fall.
    from: Gold I
    to: Platinum IV
  recaps:
    - title: Big moments get an animation
      text: Nobody in the channel can miss them.
      cards:
        - title: Pentakill.
          text: Five kills, zero modesty.
          film: penta
          height: 590
          alt: "Animation: double, triple, quadra, penta, then the game card"
        - title: Goal reached.
          text: The rank set with /goal is in the bag.
          film: goal_reached
          height: 480
          alt: "Animation: the bar fills up, then the Platinum IV emblem appears"
    - title: At night, the bill comes in
      text: A recap when a player stops, then the whole server's LP count overnight.
      cards:
        - title: Session recap.
          text: 2W-0L after 2 games, 2W-4L by the end.
          image: session
          height: 504
          alt: "Session recap: 2 wins, 4 losses"
        - title: Daily LP recap.
          text: Who gained some, who gave them away.
          image: daily_lp
          height: 641
          alt: LP gained and lost during the day by four players
    - title: Every week, the leaderboard
      text: Who played the most, who won the most, and who should have stopped.
      cards:
        - title: The podium.
          text: By games and by wins.
          film: podium
          height: 624
          alt: Weekly leaderboard, by games and by wins
        - title: The awards.
          text: The cursed duo gets one too.
          image: awards
          height: 751
          alt: "Weekly awards: biggest drop, cursed duo, most deaths…"
  explore:
    title: Settle every argument
    text: One command, and the numbers are there.
    tabs:
      - name: /compare
        text: Two players face to face
        image: compare
        height: 890
        alt: Two players compared on seven points
      - name: /profile
        text: Ranks, LP graph, favorite champions
        image: profile
        height: 900
        alt: A player's profile, with their LP graph
      - name: /champion
        text: Your stats against your rank's average
        image: champion
        height: 896
        alt: Stats on Ahri compared with the average for the rank
      - name: /goal
        text: The server's rank goals
        image: goals
        height: 790
        alt: Progress of three players towards their rank goal
      - name: /history
        text: The last five games
        image: history
        height: 893
        alt: A player's last five games
      - name: Details button
        text: All ten players in the game
        image: details
        height: 893
        alt: Champions, KDA and damage of the ten players in a game
  start:
    title: Ready in three commands
    steps:
      - title: Pick the channel
        text: Once the bot is invited, type this where you want the alerts.
        command: /setup_channel
      - title: Add your friends
        text: One name and one tag per player. Everyone links their account to Discord in one click.
        command: "/add riot_id:Faker tag:T1"
      - title: Test it
        text: A fake alert, to see the result right away.
        command: /test_alert
    after: You need the "Manage Server" permission to invite the bot.
---

!!! warning "Private channel: add the BotDiff role"
    In *Edit Channel → Permissions*, add the **BotDiff** role, with "View Channel",
    "Send Messages", "Embed Links", "Attach Files" and "Manage Webhooks".
    Without it, commands reply but alerts never arrive.

## Frequently asked questions

??? question "Is it free?"
    Yes. The [source code](https://github.com/obitw/botdiff) is public too, and you can [host the bot yourself](installation.md).

??? question "Which permissions does it ask for?"
    View channels, send messages, embed links, attach files, use slash commands and manage webhooks (to send alerts under the player's name). It doesn't ask to be an administrator.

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
