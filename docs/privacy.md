---
description: What BotDiff stores, why, for how long, and how to have it deleted.
---

# Privacy Policy

*Last updated: January 2, 2027*

This page covers the public BotDiff bot and this website. BotDiff is run by its contributors ("we"). Its [source code](https://github.com/obitw/botdiff) is public, so everything below can be checked. If someone else hosts their own copy of the bot, they are responsible for it, not us.

## What the bot stores

**About each tracked League of Legends account**, per Discord server:

- Riot ID (name and tag) and PUUID, the identifier Riot gives to the account;
- Solo/Duo and Flex rank, with LP, the LP history and the end-of-season rank;
- games played since the account was added: result, date, duration, queue, champion, kills, deaths, assists, vision score, team, LP won or lost;
- the ranked and normal games of 2026, even from before the account was added, for `/recap`: result, date, duration, champion, deaths, pentakills, team;
- what the alerts need: current streak, last game seen, game in progress, last session recap;
- the rank goal, if there is one: target, deadline, progress.

**About Discord members**: the Discord ID of a member linked to a tracked account ("That's my account" button, or `/add` with a member), and of a member who votes on a game: their choice, the date and the result. Nothing is stored in the database for other members.

**About each Discord server**: its ID, the alert channel's ID, the live panel's channel and message IDs, the language and the settings.

When the bot is added to or removed from a server, the server's name, ID, member count and language are sent to a private Discord channel. The list of servers, with their number of tracked players, is also sent there at each start.

Anyone who can use `/add` on a server can have an account tracked there, including somebody else's. The server's managers can restrict this with `/settings`.

## Messages and logs

The bot doesn't read the server's conversations: Discord only gives it the content of messages that mention it, and of those sent to it privately. It does not save these messages in its database.

Its technical logs contain, for each command: the command and its arguments, the date, the server's ID and name, the user's Discord ID and display name, and any error. They also contain the events of the bot, such as the alerts sent and the Riot IDs concerned. They are used to fix problems and follow how the bot is running.

## Cache

To avoid asking Riot for the same thing twice, the bot keeps on its server:

- the details of finished games as Riot provides them, which include the Riot ID, the PUUID and the stats of **all ten players**, even those who aren't tracked;
- the match between a Riot ID and its PUUID, and the region of the account;
- images and champion averages, which contain no personal data.

## Why

Only to run the bot: send alerts, answer commands, compute the leaderboard, the recaps and the goals, and fix problems. The bot contains no advertising, and we don't sell this data.

## Who can see it

- **Members of the Discord server**: alerts and replies are posted in its channels.
- **Discord** carries the commands and the bot's messages, and hosts the backups (see below).
- **Riot Games** receives the Riot IDs and PUUIDs needed to look up accounts and games.
- **lolalytics.com** receives the champion, rank and position to compare for `/champion`, never who is asking or which account is concerned.
- **DPM.LOL**: the buttons under alerts are links. The site receives nothing from the bot; it is opened only if you click.

The bot's database is on the server that runs it.

## How long

| Data | Kept |
| --- | --- |
| Tracked account, games, rank, goal | until the account is removed with `/remove` |
| LP history, end-of-season rank, 2026 games | until no server tracks the account anymore |
| Link with a Discord member | until `/unlink`, or the account's removal |
| Votes on games | no automatic deletion |
| Server settings | no automatic deletion |
| Details of finished games (cache) | no automatic deletion |
| Riot ID and region (cache) | used for 24 hours, then refreshed on the next request; the old entry isn't always erased right away |
| Backups, messages about the bot's servers | no automatic deletion |
| Technical logs | no duration set by the bot |

**Backups**: a copy of the database (not of the cache) is sent every night, and each time the bot starts, to a private Discord channel. Another copy is made when the bot changes its Riot API key, and also stays on its server. Data that has just been deleted therefore remains in the earlier backups.

**Removing the bot from a server does not delete that server's data.** Remove the accounts with `/remove` first.

## Having your data deleted

- **Stop an account from being tracked**: `/remove` on each server that tracks it. Its games, its rank and its goal on that server are deleted from the database immediately. If the server restricts `/remove`, ask one of its managers.
- **Remove the link with your Discord account**: `/unlink`. You can always do it for yourself.
- **Delete your votes on games**: there is no command, [contact us](#contact).
- **Remove only a goal**: `/goal`, action *Give up my goal*.
- **Everything else** (backups, cache, logs, settings of a server the bot has left, or an account tracked on a server you aren't in): there is no command for it, [contact us](#contact).

Depending on where you live, the law may also give you the right to access your data, correct it, or object to its use, and to complain to your data protection authority (in France, the [CNIL](https://www.cnil.fr/en)).

## This website

The site has no advertising or audience measurement. It is hosted by GitHub Pages, and your browser also loads the fonts from Google Fonts and the repository's figures from GitHub: these services receive your IP address. The site remembers the chosen theme (light or dark) in your browser.

## Contact

Open an [issue on GitHub](https://github.com/obitw/botdiff/issues). **Issues are public**: don't write anything private there, only that you'd like to be contacted about your data.

## Changes

If this page changes, the date at the top is updated. Earlier versions can be read in the [page's history](https://github.com/obitw/botdiff/commits/main/docs/privacy.md).

See also the [Terms of Service](terms.md).
