"""Traductions des messages du bot (français / anglais).

La langue des messages est enregistrée par serveur : celle de la personne qui lance le premier
/setup_channel, ou le choix fait avec /language. Avant ça, les réponses aux commandes slash suivent la
langue Discord de chacun (language_of_locale), et le reste est en français.
Les noms et descriptions des commandes slash suivent, eux, la langue du client Discord
de chaque membre : texte de base en anglais, traduit en français par CommandTranslator.
"""

from __future__ import annotations

import random
import re
from collections import defaultdict, deque
from collections.abc import Hashable
from datetime import date
from functools import cache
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
        "fr": "👀 **{player}** est déjà suivi, mais lié à personne.",
        "en": "👀 **{player}** is already tracked, but not linked to anyone.",
    },
    "already_tracked_linked": {
        "fr": "👀 **{player}** est déjà suivi, et lié à <@{member}>.",
        "en": "👀 **{player}** is already tracked, and linked to <@{member}>.",
    },
    "added_linked": {
        "fr": "✅ **{player}** est maintenant surveillé !\n🔗 Lié à <@{member}>.",
        "en": "✅ **{player}** is now being tracked!\n🔗 Linked to <@{member}>.",
    },
    "claim_not_tracked": {
        "fr": "Ce joueur n'est plus suivi sur ce serveur : ajoute-le avec `/add`.",
        "en": "This player is no longer tracked on this server: add them with `/add`.",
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
        "fr": "Aucun joueur suivi. Ajoute-en un avec `/add`.",
        "en": "No tracked players. Add one with `/add`.",
    },
    "list_title": {"fr": "Joueurs suivis", "en": "Tracked players"},
    "player": {"fr": "joueur", "en": "player"},
    "list_unreachable": {
        "fr": " · ⚠️ introuvable chez Riot, alertes en pause",
        "en": " · ⚠️ not found by Riot, alerts paused",
    },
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
    "leaderboard_current": {"fr": "Classement de la semaine", "en": "This week's leaderboard"},
    "leaderboard_last": {"fr": "Classement de la semaine dernière", "en": "Last week's leaderboard"},
    "channel_set": {
        "fr": "📢 Les alertes de fin de partie seront envoyées dans <#{channel}>.",
        "en": "📢 End-of-game alerts will be posted in <#{channel}>.",
    },
    "channel_webhooks_hint": {
        "fr": "Donne-moi « Gérer les webhooks » pour que les alertes aient le nom et l'icône du joueur.",
        "en": 'Give me "Manage Webhooks" so alerts show the player\'s name and icon.',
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
    "help_title": {"fr": "BotDiff, mode d'emploi", "en": "How BotDiff works"},
    "help_about": {
        "fr": "Je suis vos comptes League of Legends et je poste une alerte à chaque partie.",
        "en": "I follow your League of Legends accounts and post an alert for every game.",
    },
    "help_start_title": {"fr": "Pour commencer", "en": "Getting started"},
    "help_start": {
        "fr": "**1.** `/setup_channel` dans le salon des alertes\n**2.** `/add riot_id:Hide on bush tag:KR1` pour chaque joueur à suivre\n**3.** `/test_alert` pour voir une alerte",
        "en": "**1.** `/setup_channel` in the alert channel\n**2.** `/add riot_id:Hide on bush tag:KR1` for each player to follow\n**3.** `/test_alert` to see an alert",
    },
    "help_group_players": {"fr": "Joueurs suivis", "en": "Tracked players"},
    "help_group_stats": {"fr": "Stats et objectifs", "en": "Stats and goals"},
    "help_group_admin": {
        "fr": "Réglages (permission « Gérer le serveur »)",
        "en": 'Settings ("Manage Server" permission)',
    },
    "help_more_title": {"fr": "Documentation", "en": "Documentation"},
    "help_more": {"fr": "{docs}", "en": "{docs}"},
    "help_mention": {
        "fr": "👋 Tape `/help` pour voir mes commandes.",
        "en": "👋 Type `/help` to see my commands.",
    },
    # ── Panneau (/setup_panel) ─────────────────────────────
    "panel_live_title": {"fr": "🎮 En game", "en": "🎮 In game"},
    "panel_ranking_title": {"fr": "🏆 Classement Solo/Duo", "en": "🏆 Solo/Duo ranking"},
    "panel_nobody": {"fr": "Personne en game.", "en": "Nobody in game."},
    "panel_no_players": {
        "fr": "Aucun joueur suivi. Ajoute-en un avec `/add`.",
        "en": "No tracked players. Add one with `/add`.",
    },
    "panel_loading": {"fr": "chargement", "en": "loading"},
    "panel_incomplete": {
        "fr": "Il manque peut-être des games.",
        "en": "Some games may be missing.",
    },
    "panel_today": {"fr": "**{lp}** aujourd'hui", "en": "**{lp}** today"},
    "panel_more": {"fr": "et {count} de plus", "en": "and {count} more"},
    "panel_updated": {"fr": "Mis à jour {when}", "en": "Updated {when}"},
    "panel_set": {
        "fr": "✅ Panneau posté dans <#{channel}>. Il se met à jour tout seul.",
        "en": "✅ Panel posted in <#{channel}>. It updates on its own.",
    },
    "panel_removed": {"fr": "✅ Panneau retiré.", "en": "✅ Panel removed."},
    "panel_removed_by_hand": {
        "fr": "✅ Le panneau ne sera plus mis à jour. Je n'ai pas pu supprimer son message : à toi de le faire.",
        "en": "✅ The panel won't be updated anymore. I couldn't delete its message: that one's on you.",
    },
    "panel_none": {"fr": "Pas de panneau sur ce serveur.", "en": "There is no panel on this server."},
    "panel_needs_channel": {
        "fr": "Choisis d'abord le salon des alertes avec `/setup_channel`.",
        "en": "Choose the alert channel first, with `/setup_channel`.",
    },
    "panel_no_thread": {
        "fr": "Pas de panneau dans un fil : il se figerait quand le fil s'archive. Choisis un salon.",
        "en": "No panel in a thread: it would freeze once the thread is archived. Pick a channel.",
    },
    "panel_missing_perms": {
        "fr": "Je ne peux pas poster dans <#{channel}> : il me manque {perms}.",
        "en": "I can't post in <#{channel}>: I'm missing {perms}.",
    },
    "panel_failed": {
        "fr": "Impossible de poster dans <#{channel}>.",
        "en": "I couldn't post in <#{channel}>.",
    },
    # ── Réglages du serveur (/settings) ────────────────────
    "settings_title": {"fr": "**Réglages du serveur**", "en": "**Server settings**"},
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
    "setting_predictions": {"fr": "Pronos win ou lose", "en": "Win or lose predictions"},
    # ── Pronos (embeds/predictions.py) ─────────────────────
    "prediction_win": {"fr": "Win", "en": "Win"},
    "prediction_lose": {"fr": "Lose", "en": "Lose"},
    "prediction_blue": {"fr": "Bleus", "en": "Blue"},
    "prediction_red": {"fr": "Rouges", "en": "Red"},
    "prediction_saved": {"fr": "🔮 C'est noté : **{choice}**.", "en": "🔮 Locked in: **{choice}**."},
    "prediction_already": {"fr": "T'as déjà voté. Assume.", "en": "You already voted. Own it."},
    "prediction_closed": {"fr": "Trop tard, les votes sont fermés.", "en": "Too late, voting is closed."},
    "prediction_own_game": {
        "fr": "C'est ta game. Joue au lieu de voter.",
        "en": "This is your game. Play it instead of voting.",
    },
    "prediction_right": {"fr": "🔮 Bien vu : {names} (+{points})", "en": "🔮 Called it: {names} (+{points})"},
    "prediction_upset": {
        "fr": "🔮 Contre tout le monde : {names} (+{points})",
        "en": "🔮 Against the crowd: {names} (+{points})",
    },
    "prediction_wrong": {"fr": "🤡 À côté : {names}", "en": "🤡 Way off: {names}"},
    "predictions_title": {"fr": "Classement des pronos", "en": "Prediction ranking"},
    "predictions_line": {
        "fr": "**{place}.** {member} · **{points}** pts · {right}/{total} ({rate} %) · meilleure série : {streak}",
        "en": "**{place}.** {member} · **{points}** pts · {right}/{total} ({rate}%) · best streak: {streak}",
    },
    "predictions_empty": {
        "fr": "Aucun prono terminé. Vote sous la prochaine alerte de début de partie.",
        "en": "No finished predictions yet. Vote under the next game started alert.",
    },
    "tracking_restricted": {
        "fr": "Sur ce serveur, il faut la permission « Gérer le serveur » pour ajouter ou retirer un joueur.",
        "en": 'On this server, adding or removing a player requires the "Manage Server" permission.',
    },
    "no_linked_account": {
        "fr": "Aucun compte n'est lié à toi sur ce serveur : précise un pseudo, ou lie ton compte : `/add` avec ton pseudo, puis « C'est mon compte ».",
        "en": "No account is linked to you on this server: give a name, or link your account: `/add` with your name, then “That's my account”.",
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
        "fr": "🧪 Exemple, avec des données fictives.",
        "en": "🧪 Example, with made-up data.",
    },
    "test_alert_sent": {"fr": "🧪 Alerte de test envoyée.", "en": "🧪 Test alert sent."},
    "test_alert_no_game": {
        "fr": "🧪 Aucune partie récente pour **{player}** : voici un exemple.",
        "en": "🧪 No recent game for **{player}**: here is an example.",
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
    "win_streak": {"fr": "{count} victoires d'affilée", "en": "{count}-game win streak"},
    "lose_streak": {"fr": "{count} défaites d'affilée", "en": "{count}-game losing streak"},
    "victory": {"fr": "Victoire", "en": "Victory"},
    "defeat": {"fr": "Défaite", "en": "Defeat"},
    # Place finale en Arène (8 équipes), à la place de Victoire / Défaite.
    # Badges de la carte de fin : place dans la partie d'après la note, et multikill.
    "place_1": {"fr": "1er", "en": "1st"},
    "place_2": {"fr": "2e", "en": "2nd"},
    "place_3": {"fr": "3e", "en": "3rd"},
    "place_other": {"fr": "{place}e", "en": "{place}th"},
    "multi_kill_2": {"fr": "DOUBLÉ", "en": "DOUBLE"},
    "multi_kill_3": {"fr": "TRIPLÉ", "en": "TRIPLE"},
    "multi_kill_4": {"fr": "QUADRA", "en": "QUADRA"},
    "multi_kill_5": {"fr": "PENTA", "en": "PENTA"},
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
    "profile_averages": {"fr": "{count} dernières parties", "en": "Last {count} games"},
    "profile_champions": {"fr": "Champions favoris : {champions}", "en": "Favorite champions: {champions}"},
    "profile_level": {"fr": "niveau {level}", "en": "level {level}"},
    "record": {"fr": "{wins}V {losses}D", "en": "{wins}W {losses}L"},
    # ── Boutons ────────────────────────────────────────────
    "button_profile": {"fr": "Profil", "en": "Profile"},
    "button_details": {"fr": "Détails", "en": "Details"},
    "button_claim": {"fr": "C'est mon compte", "en": "That's my account"},
    "button_vote": {"fr": "Voter sur Top.gg", "en": "Vote on Top.gg"},
    "team_details": {"fr": "Détails des équipes", "en": "Team details"},
    # ── Classement ─────────────────────────────────────────
    "week": {"fr": "Semaine du {start} au {end}", "en": "Week of {start} – {end}"},
    "leaderboard_empty": {"fr": "Aucune partie jouée.", "en": "No games played."},
    "most_games": {"fr": "Le plus de parties", "en": "Most games"},
    "most_wins": {"fr": "Le plus de victoires", "en": "Most wins"},
    "no_wins": {"fr": "Aucune victoire.", "en": "No wins."},
    "games_line": {
        "fr": "{place} **{player}** · {games} ({wins}V {losses}D)",
        "en": "{place} **{player}** · {games} ({wins}W {losses}L)",
    },
    "wins_line": {
        "fr": "{place} **{player}** · {wins} ({winrate:.0%})",
        "en": "{place} **{player}** · {wins} ({winrate:.0%})",
    },
    "game": {"fr": "partie", "en": "game"},
    "win": {"fr": "victoire", "en": "win"},
    "leaderboard_footer": {"fr": "Classées et normales", "en": "Ranked and normal games"},
    # ── Awards de la semaine ───────────────────────────────
    "awards_title": {"fr": "Awards de la semaine", "en": "Awards of the week"},
    "award_climber": {"fr": "Plus gros grimpeur", "en": "Biggest climber"},
    "award_faller": {"fr": "Plus grosse chute", "en": "Biggest fall"},
    "award_best_duo": {"fr": "Meilleur duo", "en": "Best duo"},
    "award_cursed_duo": {"fr": "Duo maudit", "en": "Cursed duo"},
    "award_kda": {"fr": "Meilleur KDA", "en": "Best KDA"},
    "award_deaths": {"fr": "Le plus de morts", "en": "Most deaths"},
    "award_vision": {"fr": "Pire vision", "en": "Worst vision"},
    "award_spam": {"fr": "Champion le plus joué", "en": "Most played champion"},
    "award_line": {"fr": "**{label}** : {winner} ({value})", "en": "**{label}**: {winner} ({value})"},
    "award_times": {"fr": "{champion} ×{games}", "en": "{champion} ×{games}"},
    # ── Rangs et tilt ──────────────────────────────────────
    # ── Objectifs de rang ──────────────────────────────────
    "unranked": {"fr": "Non classé", "en": "Unranked"},
    "goal_win": {"fr": "victoire", "en": "win"},
    "goal_day": {"fr": "jour", "en": "day"},
    "goal_need_link": {
        "fr": "Pour fixer un objectif, lie d'abord ton compte : `/add` avec ton pseudo, puis « C'est mon compte ».",
        "en": "To set a goal, first link your account: `/add` with your name, then “That's my account”.",
    },
    "goal_account_not_linked": {
        "fr": "**{player}** n'est lié à aucun membre : refais `/add` avec son pseudo pour le lier.",
        "en": "**{player}** is not linked to any member: run `/add` with their name again to link them.",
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
        "fr": "**{player}** est déjà **{current}** : vise plus haut que {target}.",
        "en": "**{player}** is already **{current}**: aim higher than {target}.",
    },
    "goal_rank_missing": {
        "fr": "Précise le rang visé avec l'option `rank` (ex : `/goal action:Fixer mon objectif rank:Or`).",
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
        "fr": "🎯 **{player}** vise **{target}**{deadline}.",
        "en": "🎯 **{player}** is aiming for **{target}**{deadline}.",
    },
    "goal_set_deadline": {"fr": " avant le {date}", "en": " by {date}"},
    "goal_none": {
        "fr": "**{player}** n'a pas d'objectif en cours. Fixe-en un avec `/goal`.",
        "en": "**{player}** has no goal yet. Set one with `/goal`.",
    },
    "goal_none_self": {
        "fr": "Tu n'as aucun objectif en cours. Fixe-en un avec `/goal`.",
        "en": "You have no goal yet. Set one with `/goal`.",
    },
    "goals_empty": {
        "fr": "Aucun objectif sur ce serveur. Fixe le tien avec `/goal`.",
        "en": "No goals on this server. Set yours with `/goal`.",
    },
    "goal_removed": {
        "fr": "🏳️ **{player}** abandonne son objectif **{target}**.",
        "en": "🏳️ **{player}** gives up on **{target}**.",
    },
    "goal_reached_title": {"fr": "Objectif atteint", "en": "Goal reached"},
    "tilt_loss": {"fr": "L", "en": "L"},  # une défaite, sur l'animation du tilt
    "goals_title": {"fr": "Objectifs du serveur", "en": "Server goals"},
    "goal_reminder_title": {"fr": "Objectifs du jour", "en": "Daily goal check"},
    # États (rappels et /goals)
    "goal_state_reached": {"fr": "Objectif atteint !", "en": "Goal reached!"},
    "goal_delta_up": {"fr": "+{lp} LP depuis hier", "en": "+{lp} LP since yesterday"},
    "goal_delta_down": {"fr": "−{lp} LP depuis hier", "en": "−{lp} LP since yesterday"},
    "goal_delta_none": {"fr": "0 LP depuis hier", "en": "0 LP since yesterday"},
    "goal_deadline_today": {"fr": "dernier jour", "en": "last day"},
    "goal_deadline_soon": {"fr": "J-{days}", "en": "{days} days left"},
    "goal_deadline_date": {"fr": "avant le {date}", "en": "by {date}"},
    "goal_achieved_on": {"fr": "le {date}", "en": "on {date}"},
    # Alertes immédiates (après une classée)
    # ── Bilan LP du jour ───────────────────────────────────
    "daily_lp_title": {"fr": "Bilan LP du {date}", "en": "LP recap for {date}"},
    "daily_lp_line": {
        "fr": "**{player}** · {lp} ({wins}V {losses}D)",
        "en": "**{player}** · {lp} ({wins}W {losses}L)",
    },
    "daily_lp_even": {"fr": "0 LP au total. Tout ça pour ça.", "en": "0 LP overall. All that for nothing."},
    # ── Récap de session ───────────────────────────────────
    "session_title": {"fr": "Session de {player}", "en": "{player}'s session"},
    "session_label": {"fr": "Session", "en": "Session"},
    "session_record": {"fr": "Bilan", "en": "Record"},
    "session_time": {"fr": "Temps de jeu", "en": "Playtime"},
    "session_champion": {"fr": "Champion", "en": "Champion"},
    # ── /recap : l'année du serveur ─────────────────────────
    "recap_title": {"fr": "Récap {year}", "en": "{year} recap"},
    "recap_games": {"fr": "Games", "en": "Games"},
    "recap_winrate": {"fr": "Winrate", "en": "Win rate"},
    "recap_pentas": {"fr": "Pentas", "en": "Pentas"},
    "recap_streak": {"fr": "Pire série de défaites", "en": "Worst losing streak"},
    "recap_losses": {"fr": "{count} d'affilée", "en": "{count} in a row"},
    "recap_most_pentas": {"fr": "Le plus de pentas", "en": "Most pentas"},
    "recap_most_time": {"fr": "Le plus gros no-life", "en": "Biggest no-lifer"},
    "recap_ranks_title": {"fr": "Rangs de fin de saison", "en": "End-of-season ranks"},
    "recap_record": {"fr": "{games} games · {winrate}", "en": "{games} games · {winrate}"},
    "recap_missing": {
        "fr": "Sans compter {count} joueur(s), dont les games arrivent la nuit prochaine.",
        "en": "Not counting {count} player(s), whose games will be fetched tonight.",
    },
    "recap_not_ready": {
        "fr": "Le récap {year} n'est pas prêt : {percent} % des games récupérées. Ça avance chaque nuit.",
        "en": "The {year} recap isn't ready: {percent}% of the games fetched. More every night.",
    },
    "recap_empty": {"fr": "Aucune game en {year}.", "en": "No games in {year}."},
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
    "lp_title": {"fr": "Évolution des LP", "en": "LP progress"},
    "lp_period": {"fr": "{days} jours : {delta}", "en": "{days} days: {delta}"},
    "lp_since": {"fr": "Depuis le {date} : {delta}", "en": "Since {date}: {delta}"},
    "lp_peak": {"fr": "pic {rank} ({date})", "en": "peak {rank} ({date})"},
    "lp_peak_label": {"fr": "Pic", "en": "Peak"},
    "worst_player_name": {"fr": "{name} : {line}", "en": "{name}: {line}"},
    "lp_estimated": {"fr": "pointillés : estimation", "en": "dotted: estimate"},
    "champ_title": {"fr": "{champion} · {player}", "en": "{champion} · {player}"},
    "champ_reference": {
        "fr": "{games} · moyenne **{tier}** en {lane}",
        "en": "{games} · **{tier}** average in {lane}",
    },
    "champ_all_tiers": {"fr": "tous rangs", "en": "all ranks"},
    "champ_main_lane": {"fr": "poste principal", "en": "main role"},
    "champ_line": {
        "fr": "{icon} **{stat}** {mine} (moyenne {average})",
        "en": "{icon} **{stat}** {mine} (average {average})",
    },
    "champ_average": {"fr": "Moyenne", "en": "Average"},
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
    "compare_same_player": {"fr": "Choisis deux joueurs différents.", "en": "Pick two different players."},
    "compare_no_games": {
        "fr": "Aucune classée ni normale dans les {count} dernières parties de **{player}**.",
        "en": "No ranked or normal game in **{player}**'s last {count} games.",
    },
    "compare_rank": {"fr": "Rang", "en": "Rank"},
    "compare_winrate": {"fr": "Winrate", "en": "Winrate"},
    "compare_cs": {"fr": "CS/min", "en": "CS/min"},
    "compare_vision": {"fr": "Vision", "en": "Vision"},
    "compare_score": {"fr": "Note", "en": "Rating"},
    "compare_direct": {
        "fr": "Face-à-face récents : **{left}** – **{right}**",
        "en": "Recent encounters: **{left}** – **{right}**",
    },
    "compare_verdict_even": {
        "fr": "🤝 {points} partout entre **{winner}** et **{loser}**.",
        "en": "🤝 {points} all between **{winner}** and **{loser}**.",
    },
    "compare_verdict_close": {
        "fr": "😏 **{winner}** bat **{loser}** de justesse.",
        "en": "😏 **{winner}** edges out **{loser}**.",
    },
    "compare_verdict_clear": {
        "fr": "💪 **{winner}** bat **{loser}** sans trembler.",
        "en": "💪 **{winner}** beats **{loser}** comfortably.",
    },
    "compare_verdict_crushing": {
        "fr": "💀 **{winner}** roule sur **{loser}**.",
        "en": "💀 **{winner}** crushes **{loser}**.",
    },
    "compare_footer": {
        "fr": "Sur {left} et {right} parties, classées et normales",
        "en": "Over {left} and {right} ranked and normal games",
    },
    # ── Alerte « en game » ─────────────────────────────────
    "live_unranked": {"fr": "Non classé", "en": "Unranked"},
    # ── Rangs ──────────────────────────────────────────────
    "tier_name_iron": {"fr": "Fer", "en": "Iron"},
    "tier_name_bronze": {"fr": "Bronze", "en": "Bronze"},
    "tier_name_silver": {"fr": "Argent", "en": "Silver"},
    "tier_name_gold": {"fr": "Or", "en": "Gold"},
    "tier_name_platinum": {"fr": "Platine", "en": "Platinum"},
    "tier_name_emerald": {"fr": "Émeraude", "en": "Emerald"},
    "tier_name_diamond": {"fr": "Diamant", "en": "Diamond"},
    "tier_name_master": {"fr": "Maître", "en": "Master"},
    "tier_name_grandmaster": {"fr": "Grand Maître", "en": "Grandmaster"},
    "tier_name_challenger": {"fr": "Challenger", "en": "Challenger"},
    # Tier juste en dessous, avec son article (rank_down_last).
    "tier_below_iron": {"fr": "le Fer", "en": "Iron"},
    "tier_below_bronze": {"fr": "le Bronze", "en": "Bronze"},
    "tier_below_silver": {"fr": "l'Argent", "en": "Silver"},
    "tier_below_gold": {"fr": "l'Or", "en": "Gold"},
    "tier_below_platinum": {"fr": "le Platine", "en": "Platinum"},
    "tier_below_emerald": {"fr": "l'Émeraude", "en": "Emerald"},
    "rank_flex": {"fr": "{rank} (Flex)", "en": "{rank} (Flex)"},
    "live_opposite_teams": {"fr": "Dans des équipes opposées", "en": "On opposite teams"},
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
# Moments où d'autres formulations deviennent vraies (« ça relance », « va dormir »…).
VARIANT_MOMENTS = ("first", "again", "losing", "winning", "night", "group")
VARIANT_CONTEXTS = VARIANT_MODES + VARIANT_MOMENTS
# Rien de commun avec les autres modes (ni équipe d'en face, ni mates) : ses formulations remplacent les autres.
STANDALONE_MODE = "arena"

Variants = dict[str, dict[str, tuple[str, ...]]]


def read_variants(directory: Path = MESSAGES_DIR) -> Variants:
    """Contenu de chaque fichier, par message et par langue."""
    files: Variants = {}
    for path in sorted(directory.glob("*/*.txt")):
        lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
        options = tuple(line for line in lines if line and not line.startswith("#"))
        files.setdefault(path.stem, {})[path.parent.name] = options
    return files


def split_key(key: str) -> tuple[str, list[str]]:
    """« game_started_ranked_again » → (« game_started », [« ranked », « again »])."""
    contexts: list[str] = []
    base, _, last = key.rpartition("_")
    while base and last in VARIANT_CONTEXTS:
        contexts.insert(0, last)
        key = base
        base, _, last = key.rpartition("_")
    return key, contexts


def _merged(files: Variants, key: str, lang: str) -> tuple[str, ...]:
    base, contexts = split_key(key)
    general = () if STANDALONE_MODE in contexts else files.get(base, {}).get(lang, ())
    return sum((files[f"{base}_{context}"].get(lang, ()) for context in contexts), general)


def load_variants(directory: Path = MESSAGES_DIR) -> Variants:
    """Formulations par message et par langue.

    `x_<contexte>.txt` (`x_ranked.txt`, `x_night.txt`…) complète `x.txt` avec des formulations vraies
    seulement dans ce contexte : la clé `x_<contexte>` contient les deux, `x` seulement les formulations
    valables partout. L'Arène, elle, n'utilise que son fichier.
    """
    files = read_variants(directory)
    return {key: {lang: _merged(files, key, lang) for lang in texts} for key, texts in files.items()}


def variant_key(key: str, *contexts: str | None) -> str:
    """`key` suivi des contextes qui ont leurs propres formulations pour ce message."""
    return "_".join([key, *(c for c in contexts if c and f"{key}_{c}" in MESSAGE_VARIANTS)])


VARIANT_FILES = read_variants()
MESSAGE_VARIANTS = load_variants()


@cache
def variant_options(lang: str, key: str) -> tuple[str, ...]:
    """Formulations de `key`, contextes compris (français si la langue manque)."""
    return _merged(VARIANT_FILES, key, lang) or _merged(VARIANT_FILES, key, DEFAULT_LANGUAGE)


VOWELS = ("A", "E", "É", "I", "O", "U")
MONTHS = {
    "fr": (
        "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
    ),
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
}  # fmt: skip


# « de {target} » devient « d'Or IV » : seulement devant un rang, jamais devant un pseudo.
_ELISION = re.compile(r"\b(d|qu)e (\*\*)?\{(old|new|target|current)\}", re.IGNORECASE)


def _fill(lang: str, text: str, kwargs: dict[str, object]) -> str:
    if lang == "fr":
        text = _ELISION.sub(
            lambda m: (
                f"{m[1]}'{m[2] or ''}{{{m[3]}}}" if str(kwargs.get(m[3], "")).startswith(VOWELS) else m[0]
            ),
            text,
        )
    return text.format(**kwargs)


def t(lang: str, key: str, **kwargs: object) -> str:
    """Message `key` dans la langue `lang` (français si la langue ou la traduction manque)."""
    texts = MESSAGES[key]
    return _fill(lang, texts.get(lang, texts[DEFAULT_LANGUAGE]), kwargs)


def variant_count(lang: str, key: str) -> int:
    return len(variant_options(lang, key))


def variant(lang: str, key: str, index: int, **kwargs: object) -> str:
    """Une des formulations de `key` : la n° `index` (modulo leur nombre)."""
    options = variant_options(lang, key)
    return _fill(lang, options[index % len(options)], kwargs)


class VariantPicker:
    """Tire une formulation au hasard, sans reprendre celles utilisées récemment au même endroit.

    L'historique est tenu par « portée » (en pratique, le serveur Discord) et par message :
    la moitié des formulations d'un message, les plus récentes, sont exclues du tirage.
    Deux messages de suite sont donc toujours différents, et avec 6 formulations,
    trois messages de suite aussi. Les contextes d'un même message (classée, nuit…) partagent leur historique.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._recent: dict[tuple[Hashable, str], deque[str]] = defaultdict(deque)

    def index(self, scope: Hashable, lang: str, key: str) -> int:
        options = variant_options(lang, key)
        recent = self._recent[(scope, split_key(key)[0])]
        candidates = [i for i, text in enumerate(options) if text not in recent] or list(range(len(options)))
        index = self._rng.choice(candidates)
        recent.append(options[index])
        while len(recent) > len(options) // 2:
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
    "Win or lose predictions": "Pronos win ou lose",
    "Prediction ranking: who sees wins and losses coming.": (
        "Classement des pronos : qui voit venir les wins et les loses."
    ),
    "On": "Activé",
    "Off": "Désactivé",
    "How the bot works: getting started and list of commands.": (
        "Comment marche le bot : démarrage et liste des commandes."
    ),
    "Track a LoL player, and link them to a Discord member.": (
        "Suivre un joueur LoL, et le lier à un membre Discord."
    ),
    "Stop tracking a player.": "Retirer un joueur de la surveillance.",
    "Show the tracked players.": "Afficher la liste des joueurs surveillés.",
    "This week's leaderboard: who played and won the most games.": (
        "Classement de la semaine : qui a joué et gagné le plus de parties."
    ),
    "The server's 2026 recap: games, awards and final ranks.": (
        "Récap 2026 du serveur : games, awards et rangs finaux."
    ),
    "week": "semaine",
    "Week to show (current week by default)": "Semaine à afficher (par défaut, la semaine en cours)",
    "This week": "Cette semaine",
    "Last week": "Semaine dernière",
    "Use this channel for end-of-game alerts.": "Définir ce salon comme canal d'alertes de fin de partie.",
    "Live panel: who is in game, and the server's ranking.": (
        "Panneau en direct : qui est en game, et le classement du serveur."
    ),
    "channel": "salon",
    "Channel of the panel (this one by default)": "Salon du panneau (celui-ci par défaut)",
    "Post the panel (by default) or remove it": "Poster le panneau (par défaut) ou le retirer",
    "Post the panel": "Poster le panneau",
    "Remove the panel": "Retirer le panneau",
    "Simulate an alert (to check how it looks).": "Simuler une alerte (pour tester le rendu).",
    "alert": "alerte",
    "Alert to simulate (end of game by default)": "Alerte à simuler (fin de partie par défaut)",
    "End of game": "Fin de partie",
    "Defeat": "Défaite",
    "Game with a friend": "Partie avec un ami",
    "Pentakill": "Pentakill",
    "Game started": "Début de partie",
    "Promotion (Gold → Platinum)": "Montée (Or → Platine)",
    "Demotion (Gold → Silver)": "Descente (Or → Argent)",
    "Division gained": "Division gagnée",
    "Division lost": "Division perdue",
    "Goal reached": "Objectif atteint",
    "Goal almost reached": "Objectif tout proche",
    "Tilt": "Tilt",
    "Weekly leaderboard": "Classement de la semaine",
    "Daily goal check": "Objectifs du jour",
    "Session recap": "Récap de session",
    "Show a player's last 5 games.": "Afficher les 5 dernières parties d'un joueur.",
    "Show a player's full profile and stats.": "Afficher le profil complet et les statistiques d'un joueur.",
    "Change the bot's language on this server.": "Changer la langue du bot sur ce serveur.",
    "Unlink a tracked LoL account from its Discord member.": "Délier un compte LoL suivi de son membre Discord.",
    "member": "membre",
    "Discord member to link (optional)": "Membre Discord à lier (facultatif)",
    "language": "langue",
    "Language of the bot's messages": "Langue des messages du bot",
    "Riot name of the player (e.g. Faker or Faker#T1)": "Nom Riot du joueur (ex : Faker ou Faker#T1)",
    "Riot name of the player (empty: made-up player)": "Nom Riot du joueur (vide : joueur fictif)",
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
        "Division à atteindre (IV par défaut, ignorée pour Maître)"
    ),
    "deadline": "date_limite",
    "Optional deadline, DD/MM/YYYY (e.g. 31/12/2026)": "Date limite facultative, JJ/MM/AAAA (ex : 31/12/2026)",
    "Iron": "Fer",
    "Bronze": "Bronze",
    "Silver": "Argent",
    "Gold": "Or",
    "Platinum": "Platine",
    "Emerald": "Émeraude",
    "Diamond": "Diamant",
    "Master": "Maître",
    "Grandmaster": "Grand Maître",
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
