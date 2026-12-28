"""Traductions des messages du bot (français / anglais).

La langue des messages est enregistrée par serveur : celle de la personne qui lance le premier
/setup_channel, ou le choix fait avec /language. Avant ça, les réponses aux commandes slash suivent la
langue Discord de chacun (language_of_locale), et le reste est en français.
Les noms et descriptions des commandes slash suivent, eux, la langue du client Discord
de chaque membre : texte de base en anglais, traduit en français par CommandTranslator.
"""

from __future__ import annotations

import random
from collections import defaultdict, deque
from collections.abc import Hashable
from datetime import date
from pathlib import Path

import discord
from discord import app_commands

DEFAULT_LANGUAGE = "fr"
LANGUAGES = {"fr": "Français", "en": "English"}

MESSAGES: dict[str, dict[str, str]] = {
    # ── Commandes ──────────────────────────────────────────
    "added": {
        "fr": "✅ **{player}** est maintenant surveillé !",
        "en": "✅ **{player}** is now being tracked!",
    },
    "already_tracked": {
        "fr": "⚠️ **{player}** est déjà dans la liste de surveillance.",
        "en": "⚠️ **{player}** is already being tracked.",
    },
    "player_limit": {
        "fr": (
            "Ce serveur suit déjà {count} joueurs, et la limite est de {limit}. "
            "Retire-en un avec `/remove` avant d'en ajouter un autre."
        ),
        "en": (
            "This server already tracks {count} players, and the limit is {limit}. "
            "Remove one with `/remove` before adding another."
        ),
    },
    "removed": {
        "fr": "🗑️ **{player}** a été retiré de la surveillance.",
        "en": "🗑️ **{player}** is no longer being tracked.",
    },
    "not_in_list": {
        "fr": "⚠️ **{player}** n'est pas dans la liste.",
        "en": "⚠️ **{player}** is not in the list.",
    },
    "list_empty": {
        "fr": "📋 Aucun joueur surveillé pour le moment.\nUtilise `/add` pour en ajouter.",
        "en": "📋 No players tracked yet.\nUse `/add` to add one.",
    },
    "list_title": {"fr": "📋  Joueurs surveillés", "en": "📋  Tracked players"},
    "list_unreachable": {
        "fr": " · ⚠️ introuvable chez Riot, alertes en pause",
        "en": " · ⚠️ not found by Riot, alerts paused",
    },
    "list_footer": {"fr": "{count} joueur(s)", "en": "{count} player(s)"},
    "list_footer_linked": {
        "fr": ", {count} lié(s) à un membre Discord",
        "en": ", {count} linked to a Discord member",
    },
    "linked_to": {"fr": "🔗 Lié à <@{member}>.", "en": "🔗 Linked to <@{member}>."},
    "linked": {
        "fr": "🔗 **{player}** est maintenant lié à <@{member}>.",
        "en": "🔗 **{player}** is now linked to <@{member}>.",
    },
    "unlinked": {
        "fr": "✂️ **{player}** n'est plus lié à <@{member}>.",
        "en": "✂️ **{player}** is no longer linked to <@{member}>.",
    },
    "not_linked": {
        "fr": "**{player}** n'est lié à aucun membre.",
        "en": "**{player}** is not linked to any member.",
    },
    "unlink_forbidden": {
        "fr": (
            "**{player}** est lié à <@{member}> : seul ce membre"
            " ou un membre avec la permission « Gérer le serveur » peut le délier."
        ),
        "en": (
            "**{player}** is linked to <@{member}>: only that member"
            " or a member with the “Manage Server” permission can unlink it."
        ),
    },
    "link_others_forbidden": {
        "fr": "Seuls les membres avec la permission « Gérer le serveur » peuvent lier un compte à quelqu'un d'autre.",
        "en": "Only members with the “Manage Server” permission can link an account to someone else.",
    },
    "already_linked": {
        "fr": "**{player}** est déjà lié à <@{member}>.",
        "en": "**{player}** is already linked to <@{member}>.",
    },
    "not_tracked": {
        "fr": "**{player}** n'est pas suivi sur ce serveur : ajoute-le avec `/add`.",
        "en": "**{player}** is not tracked on this server: add them with `/add`.",
    },
    "leaderboard_current": {"fr": "🏆  Classement de la semaine", "en": "🏆  This week's leaderboard"},
    "leaderboard_last": {
        "fr": "📅  Classement de la semaine dernière",
        "en": "📅  Last week's leaderboard",
    },
    "channel_set": {
        "fr": "📢 Les alertes de fin de partie seront envoyées dans <#{channel}>.",
        "en": "📢 End-of-game alerts will be posted in <#{channel}>.",
    },
    "channel_missing_perms": {
        "fr": (
            "⚠️ Je ne peux pas poster les alertes dans ce salon : il me manque {perms}. "
            "Si le salon est privé, ajoute le rôle **BotDiff** à ses permissions, puis relance `/setup_channel`."
        ),
        "en": (
            "⚠️ I can't post alerts in this channel: I'm missing {perms}. "
            "If the channel is private, add the **BotDiff** role to its permissions, then run `/setup_channel` again."
        ),
    },
    "perm_view_channel": {"fr": "« Voir le salon »", "en": '"View Channel"'},
    "perm_send_messages": {"fr": "« Envoyer des messages »", "en": '"Send Messages"'},
    "perm_embed_links": {"fr": "« Intégrer des liens »", "en": '"Embed Links"'},
    "perm_attach_files": {"fr": "« Joindre des fichiers »", "en": '"Attach Files"'},
    "language_set": {
        "fr": "🌐 Le bot parle maintenant français.",
        "en": "🌐 The bot now speaks English.",
    },
    # ── Aide (/help) ───────────────────────────────────────
    "help_title": {"fr": "👋  BotDiff, mode d'emploi", "en": "👋  How BotDiff works"},
    "help_about": {
        "fr": (
            "Je surveille des comptes League of Legends et je poste une alerte dans ton serveur à chaque partie : "
            "champion, KDA, dégâts, LP gagnés ou perdus. J'annonce aussi les changements de rang, les séries "
            "et les tilts, et je tiens le classement de la semaine."
        ),
        "en": (
            "I follow League of Legends accounts and post an alert in your server for every game: "
            "champion, KDA, damage, LP gained or lost. I also announce rank changes, streaks "
            "and tilts, and keep a weekly leaderboard."
        ),
    },
    "help_start_title": {"fr": "🚀 Pour commencer", "en": "🚀 Getting started"},
    "help_start": {
        "fr": (
            "**1.** `/setup_channel` dans le salon qui recevra les alertes\n"
            "**2.** `/add riot_id:Hide on bush tag:KR1` pour chaque joueur à suivre\n"
            "**3.** `/test_alert` pour voir tout de suite à quoi ressemble une alerte\n"
            "Les étapes 1 et 3 demandent la permission « Gérer le serveur »."
        ),
        "en": (
            "**1.** `/setup_channel` in the channel that will receive the alerts\n"
            "**2.** `/add riot_id:Hide on bush tag:KR1` for each player to follow\n"
            "**3.** `/test_alert` to see right away what an alert looks like\n"
            'Steps 1 and 3 require the "Manage Server" permission.'
        ),
    },
    "help_group_players": {"fr": "👥 Joueurs suivis", "en": "👥 Tracked players"},
    "help_group_stats": {"fr": "📊 Stats et objectifs", "en": "📊 Stats and goals"},
    "help_group_admin": {
        "fr": "🔒 Réglages (permission « Gérer le serveur »)",
        "en": '🔒 Settings ("Manage Server" permission)',
    },
    "help_more_title": {"fr": "💡 Bon à savoir", "en": "💡 Good to know"},
    "help_more": {
        "fr": (
            "🌐 `/language` change la langue du bot (français ou anglais).\n"
            "📖 Documentation complète : {docs}"
        ),
        "en": (
            "🌐 `/language` changes the bot's language (English or French).\n📖 Full documentation: {docs}"
        ),
    },
    "help_mention": {
        "fr": "👋 Tape `/help` pour voir comment je marche et la liste de mes commandes.",
        "en": "👋 Type `/help` to see how I work and the list of my commands.",
    },
    # ── Réglages du serveur (/settings) ────────────────────
    "settings_title": {"fr": "⚙️ **Réglages du serveur**", "en": "⚙️ **Server settings**"},
    "settings_line": {"fr": "{label} : **{state}**", "en": "{label}: **{state}**"},
    "settings_on": {"fr": "activé", "en": "on"},
    "settings_off": {"fr": "désactivé", "en": "off"},
    "settings_hint": {
        "fr": "Pour en changer un : `/settings`, avec le réglage et la valeur.",
        "en": "To change one: `/settings`, with the setting and the value.",
    },
    "setting_managers_only": {
        "fr": "`/add` et `/remove` réservés à la permission « Gérer le serveur »",
        "en": '`/add` and `/remove` restricted to the "Manage Server" permission',
    },
    "setting_daily_lp": {"fr": "Bilan LP du jour", "en": "Daily LP recap"},
    "setting_live_alerts": {"fr": "Alertes de début de partie", "en": "Game started alerts"},
    "tracking_restricted": {
        "fr": "Sur ce serveur, il faut la permission « Gérer le serveur » pour ajouter ou retirer un joueur.",
        "en": 'On this server, adding or removing a player requires the "Manage Server" permission.',
    },
    "no_linked_account": {
        "fr": "Aucun compte n'est lié à toi sur ce serveur : précise un pseudo, ou lie ton compte avec `/link`.",
        "en": "No account is linked to you on this server: give a name, or link your account with `/link`.",
    },
    "several_linked_accounts": {
        "fr": "Plusieurs comptes sont liés à toi ({players}) : précise le pseudo.",
        "en": "Several accounts are linked to you ({players}): give the name.",
    },
    "tag_unknown": {
        "fr": "**{name}** n'est pas suivi sur ce serveur : précise son tag.",
        "en": "**{name}** is not tracked on this server: please give their tag.",
    },
    "tag_ambiguous": {
        "fr": "Plusieurs joueurs suivis s'appellent **{name}** ({tags}) : précise le tag.",
        "en": "Several tracked players are named **{name}** ({tags}): please give the tag.",
    },
    "test_alert_example": {
        "fr": "🧪 Exemple avec un joueur et une partie fictifs. Ajoute un pseudo et un tag pour voir une vraie partie.",
        "en": "🧪 Example with a made-up player and game. Add a Riot name and tag to see a real game.",
    },
    "test_alert_no_game": {
        "fr": "🧪 Aucune partie récente pour **{player}** : voici un exemple avec un joueur et une partie fictifs.",
        "en": "🧪 No recent game for **{player}**: here is an example with a made-up player and game.",
    },
    "no_recent_games": {
        "fr": "Aucune partie récente trouvée pour **{player}**.",
        "en": "No recent games found for **{player}**.",
    },
    # ── Erreurs ────────────────────────────────────────────
    "error_not_found": {
        "fr": "❌ Joueur ou partie introuvable. Vérifie le pseudo et le tag.",
        "en": "❌ Player or game not found. Check the name and the tag.",
    },
    "error_api_key": {
        "fr": "❌ La clé API Riot est invalide ou a expiré.",
        "en": "❌ The Riot API key is invalid or has expired.",
    },
    "error_rate_limit": {
        "fr": "❌ Trop de requêtes vers l'API Riot, réessaie dans une minute.",
        "en": "❌ Too many requests to the Riot API, try again in a minute.",
    },
    "error_no_response": {
        "fr": "❌ L'API Riot ne répond pas, réessaie plus tard.",
        "en": "❌ The Riot API is not responding, try again later.",
    },
    "error_unavailable": {
        "fr": "❌ L'API Riot est indisponible pour le moment, réessaie plus tard.",
        "en": "❌ The Riot API is unavailable right now, try again later.",
    },
    "error_internal": {"fr": "❌ Une erreur interne est survenue.", "en": "❌ An internal error occurred."},
    # ── Cartes de partie ───────────────────────────────────
    # Série en cours (carte de fin de partie, alerte en game)
    "win_streak": {"fr": "🔥 {count} victoires d'affilée", "en": "🔥 {count}-game win streak"},
    "lose_streak": {"fr": "🥶 {count} défaites d'affilée", "en": "🥶 {count}-game losing streak"},
    "victory": {"fr": "Victoire", "en": "Victory"},
    "defeat": {"fr": "Défaite", "en": "Defeat"},
    # Place finale en Arène (8 équipes), à la place de Victoire / Défaite.
    "arena_place_1": {"fr": "1ʳᵉ place", "en": "1st place"},
    "arena_place_2": {"fr": "2ᵉ place", "en": "2nd place"},
    "arena_place_3": {"fr": "3ᵉ place", "en": "3rd place"},
    "arena_place_4": {"fr": "4ᵉ place", "en": "4th place"},
    "arena_place_5": {"fr": "5ᵉ place", "en": "5th place"},
    "arena_place_6": {"fr": "6ᵉ place", "en": "6th place"},
    "arena_place_7": {"fr": "7ᵉ place", "en": "7th place"},
    "arena_place_8": {"fr": "8ᵉ place", "en": "8th place"},
    "damage": {"fr": "{damage} dégâts", "en": "{damage} damage"},
    # ── Profil ─────────────────────────────────────────────
    "profile_no_games": {"fr": "Aucune partie récente trouvée.", "en": "No recent games found."},
    "profile_damage": {"fr": "Dégâts", "en": "Damage"},
    "profile_averages": {"fr": "📊 Moyennes ({count} parties)", "en": "📊 Averages ({count} games)"},
    "profile_champions": {"fr": "👑 Champions favoris", "en": "👑 Favorite champions"},
    # ── Boutons ────────────────────────────────────────────
    "button_profile": {"fr": "Profil", "en": "Profile"},
    "button_details": {"fr": "Détails", "en": "Details"},
    "button_vote": {"fr": "Voter sur Top.gg", "en": "Vote on Top.gg"},
    "stalking": {
        "fr": "🕵️‍♂️ **{user}** est en train de stalker en cachette...",
        "en": "🕵️‍♂️ **{user}** is secretly stalking...",
    },
    "calculator": {
        "fr": "🤓 **{user}** sort la calculatrice pour juger qui a fait le moins de dégâts...",
        "en": "🤓 **{user}** pulls out the calculator to see who did the least damage...",
    },
    "team_details": {"fr": "📊 Détails des Équipes", "en": "📊 Team Details"},
    # ── Classement ─────────────────────────────────────────
    "week": {"fr": "Semaine du {start} au {end}", "en": "Week of {start} – {end}"},
    "leaderboard_empty": {
        "fr": "Aucune partie jouée par les joueurs suivis. 😴",
        "en": "No games played by tracked players. 😴",
    },
    "most_games": {"fr": "🎮 Le plus de parties", "en": "🎮 Most games"},
    "most_wins": {"fr": "🏆 Le plus de victoires", "en": "🏆 Most wins"},
    "no_wins": {"fr": "Aucune victoire… 💀", "en": "No wins… 💀"},
    "games_line": {
        "fr": "{place} **{player}** — {games} ({wins}V / {losses}D)",
        "en": "{place} **{player}** — {games} ({wins}W / {losses}L)",
    },
    "wins_line": {
        "fr": "{place} **{player}** — {wins} ({winrate:.0%} de victoires)",
        "en": "{place} **{player}** — {wins} ({winrate:.0%} win rate)",
    },
    "game": {"fr": "partie", "en": "game"},
    "win": {"fr": "victoire", "en": "win"},
    "leaderboard_footer": {
        "fr": "Parties classées et normales, hors remakes",
        "en": "Ranked and normal games, remakes excluded",
    },
    # ── Awards de la semaine ───────────────────────────────
    "awards_title": {"fr": "🏅  Les Awards de la semaine", "en": "🏅  Awards of the week"},
    "awards_footer": {
        "fr": "Moyennes à partir de {average} parties, duos à partir de {duo} parties ensemble",
        "en": "Averages from {average} games, duos from {duo} games together",
    },
    "award_climber": {
        "fr": "📈 **Plus gros grimpeur** : {name} ({lp})",
        "en": "📈 **Biggest climber**: {name} ({lp})",
    },
    "award_faller": {
        "fr": "📉 **Plus grosse chute** : {name} ({lp})",
        "en": "📉 **Biggest fall**: {name} ({lp})",
    },
    "award_best_duo": {
        "fr": "🤝 **Meilleur duo** : {names} ({wins}V / {losses}D ensemble)",
        "en": "🤝 **Best duo**: {names} ({wins}W / {losses}L together)",
    },
    "award_cursed_duo": {
        "fr": "💔 **Duo maudit** : {names} ({wins}V / {losses}D ensemble)",
        "en": "💔 **Cursed duo**: {names} ({wins}W / {losses}L together)",
    },
    "award_kda": {
        "fr": "🎯 **Meilleur KDA** : {name} ({kda:.2f} KDA sur {games} parties)",
        "en": "🎯 **Best KDA**: {name} ({kda:.2f} KDA over {games} games)",
    },
    "award_deaths": {
        "fr": "💀 **Le plus de morts** : {name} ({deaths} morts en {games} parties)",
        "en": "💀 **Most deaths**: {name} ({deaths} deaths in {games} games)",
    },
    "award_vision": {
        "fr": "🙈 **Pire vision** : {name} ({vision:.1f} de vision par partie)",
        "en": "🙈 **Worst vision**: {name} ({vision:.1f} vision per game)",
    },
    "award_spam": {
        "fr": "🔁 **Champion le plus spammé** : {name} ({games} parties sur {champion})",
        "en": "🔁 **Most spammed champion**: {name} ({games} games on {champion})",
    },
    # ── Rangs et tilt ──────────────────────────────────────
    # ── Objectifs de rang ──────────────────────────────────
    "unranked": {"fr": "Non classé", "en": "Unranked"},
    "goal_win": {"fr": "victoire", "en": "win"},
    "goal_need_link": {
        "fr": "Pour fixer un objectif, lie d'abord ton compte LoL avec `/link` 🔗",
        "en": "To set a goal, first link your LoL account with `/link` 🔗",
    },
    "goal_account_not_linked": {
        "fr": "**{player}** n'est lié à aucun membre : lie-le d'abord avec `/link`.",
        "en": "**{player}** is not linked to any member: link it first with `/link`.",
    },
    "goal_forbidden": {
        "fr": (
            "L'objectif de **{player}** appartient à <@{member}> : seul ce membre"
            " ou un membre avec la permission « Gérer le serveur » peut le modifier."
        ),
        "en": (
            "**{player}**'s goal belongs to <@{member}>: only that member"
            " or a member with the Manage Server permission can change it."
        ),
    },
    "goal_already_there": {
        "fr": "**{player}** est déjà **{current}** : vise plus haut que {target} 😏",
        "en": "**{player}** is already **{current}**: aim higher than {target} 😏",
    },
    "goal_rank_missing": {
        "fr": "Précise le rang visé avec l'option `rank` (ex : `/goal action:Fixer mon objectif rank:Gold`).",
        "en": "Give the rank you're aiming for with the `rank` option (e.g. `/goal action:Set my goal rank:Gold`).",
    },
    "goal_bad_date": {
        "fr": "Date invalide : utilise le format JJ/MM/AAAA (ex : 31/12/2026).",
        "en": "Invalid date: use the DD/MM/YYYY format (e.g. 31/12/2026).",
    },
    "goal_past_date": {
        "fr": "La date limite doit être aujourd'hui ou plus tard.",
        "en": "The deadline must be today or later.",
    },
    "goal_set": {
        "fr": "🎯 Objectif fixé pour **{player}** : **{target}**{deadline}.\nDépart : {start}. Point quotidien à 19 h !",
        "en": "🎯 Goal set for **{player}**: **{target}**{deadline}.\nStarting from: {start}. Daily check at 7 pm!",
    },
    "goal_set_deadline": {"fr": " avant le {date}", "en": " by {date}"},
    "goal_none": {
        "fr": "**{player}** n'a pas d'objectif en cours. Fixe-en un avec `/goal set`.",
        "en": "**{player}** has no goal yet. Set one with `/goal set`.",
    },
    "goal_none_self": {
        "fr": "Tu n'as aucun objectif en cours. Fixe-en un avec `/goal set` 🎯",
        "en": "You have no goal yet. Set one with `/goal set` 🎯",
    },
    "goals_empty": {
        "fr": "🎯 Aucun objectif sur ce serveur pour l'instant. Lance-toi avec `/goal set` !",
        "en": "🎯 No goals on this server yet. Get started with `/goal set`!",
    },
    "goal_removed": {
        "fr": "🏳️ **{player}** abandonne son objectif **{target}**. On ne dira rien… ou presque.",
        "en": "🏳️ **{player}** gives up on **{target}**. We won't say a word… almost.",
    },
    "goals_title": {"fr": "🎯  Objectifs du serveur", "en": "🎯  Server goals"},
    "goal_reminder_title": {"fr": "🎯  Point objectifs du jour", "en": "🎯  Daily goal check"},
    "goal_footer": {
        "fr": "Estimation : ~{lp} LP par victoire  •  Solo/Duo uniquement",
        "en": "Estimate: ~{lp} LP per win  •  Solo/Duo only",
    },
    # États (rappels et /goals)
    "goal_state_reached": {"fr": "✅ Objectif atteint !", "en": "✅ Goal reached!"},
    "goal_delta_up": {"fr": "📈 +{lp} LP depuis hier", "en": "📈 +{lp} LP since yesterday"},
    "goal_delta_down": {"fr": "📉 −{lp} LP depuis hier", "en": "📉 −{lp} LP since yesterday"},
    "goal_delta_none": {"fr": "➖ 0 LP depuis hier", "en": "➖ 0 LP since yesterday"},
    "goal_deadline_today": {"fr": "⏰ Dernier jour !", "en": "⏰ Last day!"},
    "goal_deadline_soon": {"fr": "⏰ J-{days}", "en": "⏰ {days} days left"},
    "goal_deadline_date": {"fr": "📅 avant le {date}", "en": "📅 by {date}"},
    "goal_achieved_on": {"fr": "le {date}", "en": "on {date}"},
    # Alertes immédiates (après une classée)
    # ── Bilan LP du jour ───────────────────────────────────
    "daily_lp_title": {"fr": "🌃  Bilan LP du {date}", "en": "🌃  LP recap for {date}"},
    "daily_lp_line": {
        "fr": "{icon} **{player}** : **{lp}** · {wins}V / {losses}D",
        "en": "{icon} **{player}**: **{lp}** · {wins}W / {losses}L",
    },
    "daily_lp_total": {"fr": "🧮 Total du serveur : **{lp}**", "en": "🧮 Server total: **{lp}**"},
    "daily_lp_even": {
        "fr": "0 LP au total. Toute une journée pour rester exactement au même endroit.",
        "en": "0 LP overall. A whole day to stay in the exact same place.",
    },
    "daily_lp_footer": {
        "fr": "Solo/Duo, de minuit à minuit  •  /settings pour couper ce bilan",
        "en": "Solo/Duo, midnight to midnight  •  /settings to turn this recap off",
    },
    # ── Récap de session ───────────────────────────────────
    "session_title": {"fr": "🌙  Fin de session pour {player}", "en": "🌙  Session over for {player}"},
    "session_record": {
        "fr": "📊 **{games}** · {wins}V / {losses}D ({winrate} %)",
        "en": "📊 **{games}** · {wins}W / {losses}L ({winrate}%)",
    },
    "session_lp_up": {"fr": "📈 **+{lp} LP** sur la session", "en": "📈 **+{lp} LP** this session"},
    "session_lp_down": {"fr": "📉 **−{lp} LP** sur la session", "en": "📉 **−{lp} LP** this session"},
    "session_playtime": {"fr": "⏱️ {time} de jeu", "en": "⏱️ {time} of play"},
    "session_champion": {
        "fr": "🎭 Champion le plus joué : **{champion}** ({wins}V / {losses}D)",
        "en": "🎭 Most played: **{champion}** ({wins}W / {losses}L)",
    },
    # ── /champion : stats sur un champion comparées à lolalytics ─
    "champion_unknown": {
        "fr": "Champion inconnu : **{champion}**.",
        "en": "Unknown champion: **{champion}**.",
    },
    "champion_no_games": {
        "fr": "Aucune partie de **{champion}** dans les {count} dernières classées Solo/Duo de **{player}**.",
        "en": "No **{champion}** game in **{player}**'s last {count} Ranked Solo/Duo games.",
    },
    "lolalytics_unavailable": {
        "fr": "Impossible de récupérer les moyennes sur lolalytics pour le moment. Réessaie plus tard.",
        "en": "Couldn't get the averages from lolalytics right now. Try again later.",
    },
    # ── LP dans /profile ───────────────────────────────────
    "lp_title": {"fr": "📈 Évolution des LP", "en": "📈 LP progress"},
    "lp_period": {"fr": "{days} jours : {delta}", "en": "{days} days: {delta}"},
    "lp_since": {"fr": "Depuis le {date} : {delta}", "en": "Since {date}: {delta}"},
    "lp_peak": {"fr": "🏔️ Pic : **{rank}** ({date})", "en": "🏔️ Peak: **{rank}** ({date})"},
    "champ_title": {"fr": "📊  {champion} — {player}", "en": "📊  {champion} — {player}"},
    "champ_reference": {
        "fr": "Comparé aux joueurs **{tier}** en **{lane}**",
        "en": "Compared to **{tier}** players in **{lane}**",
    },
    "champ_sample": {"fr": " ({games} parties sur lolalytics)", "en": " ({games} games on lolalytics)"},
    "champ_yours": {
        "fr": "**{games}** sur {champion} parmi les {count} dernières classées Solo/Duo",
        "en": "**{games}** on {champion} in the last {count} Ranked Solo/Duo games",
    },
    "champ_all_tiers": {"fr": "tous rangs", "en": "all ranks"},
    "champ_main_lane": {"fr": "poste principal", "en": "main role"},
    "champ_line": {
        "fr": "{icon} **{stat}** : {mine} · moyenne {average} ({gap})",
        "en": "{icon} **{stat}**: {mine} · average {average} ({gap})",
    },
    "champ_summary": {
        "fr": "Au-dessus de la moyenne sur **{better}** stats sur {total}.",
        "en": "Above average on **{better}** of {total} stats.",
    },
    "champ_footer": {
        "fr": "Moyennes par partie : lolalytics.com · patch actuel · Solo/Duo",
        "en": "Per-game averages: lolalytics.com · current patch · Solo/Duo",
    },
    "champ_stat_kda": {"fr": "KDA", "en": "KDA"},
    "champ_stat_kills": {"fr": "Kills", "en": "Kills"},
    "champ_stat_deaths": {"fr": "Morts", "en": "Deaths"},
    "champ_stat_assists": {"fr": "Assists", "en": "Assists"},
    "champ_stat_cs": {"fr": "CS", "en": "CS"},
    "champ_stat_damage": {"fr": "Dégâts", "en": "Damage"},
    "champ_stat_gold": {"fr": "Or", "en": "Gold"},
    "lane_TOP": {"fr": "top", "en": "top"},
    "lane_JUNGLE": {"fr": "jungle", "en": "jungle"},
    "lane_MIDDLE": {"fr": "mid", "en": "mid"},
    "lane_BOTTOM": {"fr": "ADC", "en": "ADC"},
    "lane_UTILITY": {"fr": "support", "en": "support"},
    # ── /compare : deux joueurs face à face ────────────────
    "compare_same_player": {
        "fr": "**{player}** contre **{player}** : même là, il y aurait un perdant. Choisis deux joueurs différents.",
        "en": "**{player}** against **{player}**: even then, someone would lose. Pick two different players.",
    },
    "compare_no_games": {
        "fr": "Aucune classée ni normale dans les {count} dernières parties de **{player}**.",
        "en": "No ranked or normal game in **{player}**'s last {count} games.",
    },
    "compare_line": {"fr": "{icon} {stat} : {left} · {right}", "en": "{icon} {stat}: {left} · {right}"},
    "compare_rank": {"fr": "Rang Solo/Duo", "en": "Solo/Duo rank"},
    "compare_winrate": {"fr": "Winrate", "en": "Winrate"},
    "compare_cs": {"fr": "CS/min", "en": "CS/min"},
    "compare_vision": {"fr": "Vision", "en": "Vision"},
    "compare_score": {"fr": "Note moyenne", "en": "Average rating"},
    "compare_direct": {
        "fr": "🥊 L'un contre l'autre récemment : **{left}** – **{right}**",
        "en": "🥊 Against each other recently: **{left}** – **{right}**",
    },
    "compare_verdict_even": {
        "fr": "🤝 {points} partout. Deux joueurs, un seul niveau, et il n'est pas fou.",
        "en": "🤝 {points} all. Two players, one skill level, and it isn't a great one.",
    },
    "compare_verdict_close": {
        "fr": "😏 **{winner}** gagne {points} à {other}. **{loser}** va demander une revanche.",
        "en": "😏 **{winner}** wins {points} to {other}. **{loser}** will want a rematch.",
    },
    "compare_verdict_clear": {
        "fr": "💪 **{winner}** gagne {points} à {other}. **{loser}** peut encore dire que c'est la faute des mates.",
        "en": "💪 **{winner}** wins {points} to {other}. **{loser}** can still blame the teammates.",
    },
    "compare_verdict_crushing": {
        "fr": "💀 **{winner}** gagne {points} à {other}. Ce n'est plus une comparaison, c'est un constat d'accident.",
        "en": "💀 **{winner}** wins {points} to {other}. That's not a comparison, that's an accident report.",
    },
    "compare_footer": {
        "fr": "Dernières classées et normales : {left} contre {right}",
        "en": "Latest ranked and normal games: {left} vs {right}",
    },
    # ── Note de performance (carte d'une partie) ───────────
    "score_line": {"fr": "📝 **{score}** · {comment}", "en": "📝 **{score}** · {comment}"},
    "score_masterclass": {"fr": "masterclass, à encadrer", "en": "masterclass, frame it"},
    "score_great": {"fr": "le taf, et celui des autres", "en": "did the job, and everyone else's"},
    "score_good": {"fr": "propre, rien à dire (dommage)", "en": "clean, nothing to roast (sadly)"},
    "score_average": {"fr": "a participé", "en": "was there"},
    "score_weak": {"fr": "vu de loin, ça bougeait", "en": "from a distance, it was moving"},
    "score_bad": {"fr": "sponsor officiel d'en face", "en": "official sponsor of the enemy team"},
    "score_disaster": {"fr": "l'écran gris, version longue", "en": "gray screen, extended cut"},
    # ── Alerte « en game » ─────────────────────────────────
    "live_title": {"fr": "🎮  Partie en cours", "en": "🎮  Game in progress"},
    "live_unranked": {"fr": "Non classé", "en": "Unranked"},
    "rank_flex": {"fr": "{rank} (Flex)", "en": "{rank} (Flex)"},
    "live_opposite_teams": {"fr": "⚔️ Dans des équipes opposées", "en": "⚔️ On opposite teams"},
    # ── Files de jeu ───────────────────────────────────────
    "queue_420": {"fr": "Classée Solo/Duo", "en": "Ranked Solo/Duo"},
    "queue_440": {"fr": "Classée Flex", "en": "Ranked Flex"},
    "queue_870": {"fr": "Coop vs IA", "en": "Co-op vs AI"},
    "queue_880": {"fr": "Coop vs IA", "en": "Co-op vs AI"},
    "queue_890": {"fr": "Coop vs IA", "en": "Co-op vs AI"},
    "queue_1700": {"fr": "Arène", "en": "Arena"},
    "queue_1710": {"fr": "Arène", "en": "Arena"},
    "queue_1750": {"fr": "Arène", "en": "Arena"},
    "queue_2400": {"fr": "ARAM du chaos", "en": "ARAM: Mayhem"},
}


# ── Variantes : plusieurs formulations, pour ne pas lire la même phrase à chaque fois ──
# Une situation = un fichier par langue : messages/<langue>/<clé>.txt, une formulation par ligne
# (lignes vides et lignes commençant par « # » ignorées). Voir messages/README.md.
MESSAGES_DIR = Path(__file__).resolve().parent / "messages"


# Modes de jeu qui ont leurs propres formulations (voir models.game_mode_of).
VARIANT_MODES = ("ranked", "aram", "arena")


def load_variants(directory: Path = MESSAGES_DIR) -> dict[str, dict[str, tuple[str, ...]]]:
    """Formulations par message et par langue.

    `x_<mode>.txt` (`x_ranked.txt`, `x_aram.txt`…) complète `x.txt` avec des formulations propres
    à un mode de jeu : la clé `x_<mode>` contient les deux, `x` seulement les formulations valables
    partout.
    """
    variants: dict[str, dict[str, tuple[str, ...]]] = {}
    for path in sorted(directory.glob("*/*.txt")):
        lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
        options = tuple(line for line in lines if line and not line.startswith("#"))
        variants.setdefault(path.stem, {})[path.parent.name] = options
    for key, texts in variants.items():
        base_key, _, mode = key.rpartition("_")
        if mode in VARIANT_MODES and base_key in variants:
            for lang, extra in texts.items():
                texts[lang] = variants[base_key].get(lang, ()) + extra
    return variants


def variant_key(key: str, mode: str | None) -> str:
    """`key_<mode>` quand ce mode a ses propres formulations pour ce message, sinon `key`."""
    return f"{key}_{mode}" if mode and f"{key}_{mode}" in MESSAGE_VARIANTS else key


MESSAGE_VARIANTS = load_variants()

MONTHS = {
    "fr": (
        "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
    ),
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
}  # fmt: skip


def t(lang: str, key: str, **kwargs: object) -> str:
    """Message `key` dans la langue `lang` (français si la langue ou la traduction manque)."""
    texts = MESSAGES[key]
    return texts.get(lang, texts[DEFAULT_LANGUAGE]).format(**kwargs)


def variant_count(lang: str, key: str) -> int:
    texts = MESSAGE_VARIANTS[key]
    return len(texts.get(lang) or texts[DEFAULT_LANGUAGE])


def variant(lang: str, key: str, index: int, **kwargs: object) -> str:
    """Une des formulations de `key` : la n° `index` (modulo leur nombre)."""
    texts = MESSAGE_VARIANTS[key]
    options = texts.get(lang) or texts[DEFAULT_LANGUAGE]
    return options[index % len(options)].format(**kwargs)


class VariantPicker:
    """Tire une formulation au hasard, sans reprendre celles utilisées récemment au même endroit.

    L'historique est tenu par « portée » (en pratique, le serveur Discord) et par message :
    la moitié des formulations d'un message, les plus récentes, sont exclues du tirage.
    Deux messages de suite sont donc toujours différents, et avec 6 formulations,
    trois messages de suite aussi.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._recent: dict[tuple[Hashable, str], deque[int]] = defaultdict(deque)

    def index(self, scope: Hashable, lang: str, key: str) -> int:
        count = variant_count(lang, key)
        recent = self._recent[(scope, key)]
        candidates = [i for i in range(count) if i not in recent] or list(range(count))
        index = self._rng.choice(candidates)
        recent.append(index)
        while len(recent) > count // 2:
            recent.popleft()
        return index

    def pick(self, scope: Hashable, lang: str, key: str, **kwargs: object) -> str:
        return variant(lang, key, self.index(scope, lang, key), **kwargs)


def has(key: str) -> bool:
    return key in MESSAGES


def plural(lang: str, count: int, key: str) -> str:
    """« 3 parties » / « 3 games »."""
    word = t(lang, key)
    return f"{count} {word}{'s' if count > 1 else ''}"


def format_day(lang: str, d: date) -> str:
    month = MONTHS.get(lang, MONTHS[DEFAULT_LANGUAGE])[d.month - 1]
    return f"{month} {d.day}" if lang == "en" else f"{d.day} {month}"


# ── Commandes slash : textes de base en anglais, traduits pour les clients en français ──
COMMAND_TEXTS_FR = {
    "See or change the server's settings.": "Voir ou changer les réglages du serveur.",
    "setting": "réglage",
    "Setting to change (empty: show them all)": "Réglage à changer (vide : tous les afficher)",
    "value": "valeur",
    "Turn the setting on or off": "Activer ou désactiver le réglage",
    "Only managers can add and remove players": "Ajout et retrait réservés aux gestionnaires",
    "Game started alerts": "Alertes de début de partie",
    "Daily LP recap": "Bilan LP du jour",
    "On": "Activé",
    "Off": "Désactivé",
    "How the bot works: getting started and list of commands.": (
        "Comment marche le bot : démarrage et liste des commandes."
    ),
    "Track a LoL player.": "Ajouter un joueur LoL à la surveillance.",
    "Stop tracking a player.": "Retirer un joueur de la surveillance.",
    "Show the tracked players.": "Afficher la liste des joueurs surveillés.",
    "This week's leaderboard: who played and won the most games.": (
        "Classement de la semaine : qui a joué et gagné le plus de parties."
    ),
    "week": "semaine",
    "Week to show (current week by default)": "Semaine à afficher (par défaut, la semaine en cours)",
    "This week": "Cette semaine",
    "Last week": "Semaine dernière",
    "Use this channel for end-of-game alerts.": "Définir ce salon comme canal d'alertes de fin de partie.",
    "Simulate an end-of-game alert (to check how it looks).": (
        "Simuler une alerte de fin de partie (pour tester le rendu)."
    ),
    "alert": "alerte",
    "Alert to simulate (end of game by default)": "Alerte à simuler (fin de partie par défaut)",
    "End of game": "Fin de partie",
    "Session recap": "Récap de session",
    "Show a player's last 5 games.": "Afficher les 5 dernières parties d'un joueur.",
    "Show a player's full profile and stats.": "Afficher le profil complet et les statistiques d'un joueur.",
    "Change the bot's language on this server.": "Changer la langue du bot sur ce serveur.",
    "Link a LoL account to a Discord member (tracks it if needed).": (
        "Lier un compte LoL à un membre Discord (le suit si besoin)."
    ),
    "Unlink a tracked LoL account from its Discord member.": "Délier un compte LoL suivi de son membre Discord.",
    "member": "membre",
    "Discord member to link (defaults to you)": "Membre Discord à lier (par défaut, toi)",
    "Discord member to link (optional)": "Membre Discord à lier (facultatif)",
    "language": "langue",
    "Language of the bot's messages": "Langue des messages du bot",
    "Riot name of the player (e.g. Faker or Faker#T1)": "Nom Riot du joueur (ex : Faker ou Faker#T1)",
    "Riot name of the player (empty: example with a made-up game)": (
        "Nom Riot du joueur (vide : exemple avec une partie fictive)"
    ),
    "Riot name of the player (empty: your linked account)": "Nom Riot du joueur (vide : ton compte lié)",
    "Rank goals: set yours and see where everyone stands.": (
        "Objectifs de rang : fixe le tien et vois où chacun en est."
    ),
    "What to do": "Que faire",
    "Set my goal": "Fixer mon objectif",
    "See a goal": "Voir un objectif",
    "Whole server": "Tout le serveur",
    "Give up my goal": "Abandonner mon objectif",
    "Rank to reach (to set a goal)": "Rang à atteindre (pour fixer un objectif)",
    "rank": "rang",
    "division": "division",
    "Division to reach (IV by default, ignored for Master)": (
        "Division à atteindre (IV par défaut, ignorée pour Master)"
    ),
    "deadline": "date_limite",
    "Optional deadline, DD/MM/YYYY (e.g. 31/12/2026)": "Date limite facultative, JJ/MM/AAAA (ex : 31/12/2026)",
    "Iron": "Iron",
    "Bronze": "Bronze",
    "Silver": "Silver",
    "Gold": "Gold",
    "Platinum": "Platinum",
    "Emerald": "Emerald",
    "Diamond": "Diamond",
    "Master": "Master",
    "Grandmaster": "Grandmaster",
    "Challenger": "Challenger",
    "IV": "IV",
    "III": "III",
    "II": "II",
    "I": "I",
    "Tagline, e.g. T1 (empty if already in the name: Faker#T1)": (
        "Tagline, ex : T1 (vide s'il est déjà dans le nom : Faker#T1)"
    ),
    "Your stats on a champion compared to the average at your rank (lolalytics).": (
        "Tes stats sur un champion comparées à la moyenne de ton rang (lolalytics)."
    ),
    "Two players face to face.": "Deux joueurs face à face.",
    "opponent": "adversaire",
    "Riot name of the opponent (e.g. Faker or Faker#T1)": "Nom Riot de l'adversaire (ex : Faker ou Faker#T1)",
    "Champion (e.g. Ahri)": "Champion (ex : Ahri)",
    "Rank to compare with (empty: the player's rank)": "Rang auquel se comparer (vide : le rang du joueur)",
    "Tagline (optional if the name is tracked and unique on the server)": (
        "Tagline (facultatif si le pseudo est suivi et unique sur le serveur)"
    ),
}


def command_text(lang: str, text: str) -> str:
    """Texte d'une commande slash (description…) dans la langue `lang`, pour l'afficher dans un message."""
    return COMMAND_TEXTS_FR.get(text, text) if lang == "fr" else text


FRENCH_LOCALES = {discord.Locale.french}


def language_of_locale(locale: discord.Locale) -> str:
    """Langue du bot pour un client Discord : français s'il est en français, anglais sinon."""
    return "fr" if locale in FRENCH_LOCALES else "en"


class CommandTranslator(app_commands.Translator):
    async def translate(
        self,
        string: app_commands.locale_str,
        locale: discord.Locale,
        context: app_commands.TranslationContextTypes,
    ) -> str | None:
        if locale in FRENCH_LOCALES:
            return COMMAND_TEXTS_FR.get(string.message)
        return None
