"""Commandes slash (celles des objectifs de rang : cogs/goals.py)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.app_commands import locale_str as _
from discord.ext import commands

from cogs.accounts import RIOT_ID_OR_SELF_DESC, TAG_OPTIONAL_DESC, can_manage_guild
from cogs.goals import GoalCommands
from database import GUILD_OPTIONS, TrackedPlayer
from embeds import utils as embed_utils
from embeds.example import EXAMPLE_ICON_ID, EXAMPLE_PLAYER
from embeds.example_alerts import SERVER_ALERTS, Context, build_example
from embeds.help import HelpView, build_help_embed
from embeds.leaderboard import build_week_cards
from embeds.match import alert_text, build_match_embed
from embeds.message import card_message
from embeds.players import build_list_embed
from embeds.predictions import build_predictions_embed
from embeds.recap import build_recap_cards
from embeds.session import build_session_card
from embeds.utils import Champion, champion_choices, find_champion
from embeds.views import ClaimView
from i18n import LANGUAGES, t
from leaderboard import COUNTED_QUEUES, TIMEZONE, Week
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO, PlayerRef, name_key, split_riot_id
from predictions import ranking
from ranks import TIER_ORDER
from riot_api import RiotAPIError
from seasons import SEASON
from services import (
    COMMAND_CACHE_S,
    UserFacingError,
    load_champion_comparison,
    load_comparison,
    load_history,
    load_profile,
    user_error_message,
)
from sessions import games_from_matches, split_sessions
from webhooks import Sender
from year_history import YEAR, YEAR_END, YEAR_START
from year_recap import compute_recap

if TYPE_CHECKING:
    from bot import BotDiff

from audit import command_name, log_command, timed  # noqa: E402

logger = logging.getLogger("botdiff.commands")

AUTOCOMPLETE_LIMIT = 25  # maximum imposé par Discord
TEST_SESSION_MATCHES = 10  # parties lues chez Riot pour /test_alert alert:Session recap
# Ce qu'il faut au bot pour poster les alertes (texte, embeds, cartes en image).
ALERT_PERMISSIONS = ("view_channel", "send_messages", "embed_links", "attach_files")
PANEL_PERMISSIONS = ("view_channel", "send_messages", "embed_links")

# Textes des commandes : en anglais, traduits pour les clients Discord en français (i18n.CommandTranslator).
RIOT_ID_DESC = _("Riot name of the player (e.g. Faker or Faker#T1)")
TAG_DESC = _("Tagline, e.g. T1 (empty if already in the name: Faker#T1)")

# Noms des réglages de /settings (clés de database.GUILD_OPTIONS).
SETTING_NAMES = {
    "managers_only": _("Only managers can add and remove players"),
    "daily_lp": _("Daily LP recap"),
    "live_alerts": _("Game started alerts"),
    "predictions": _("Win or lose predictions"),
}

# Les messages citent des membres sans les notifier.
NO_PING = discord.AllowedMentions.none()


class CommandsCog(GoalCommands, commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot

    async def cog_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = getattr(error, "original", error)
        command = getattr(error, "command", None) or getattr(interaction, "command", None)
        if isinstance(original, UserFacingError):
            key = original.key
        elif isinstance(original, RiotAPIError) and original.status == 404:
            key = "error_not_found"  # pseudo ou tag mal tapé : pas un bug
        else:
            key = None
            logger.error("Erreur dans /%s", command and command.name, exc_info=original)
        log_command(
            interaction,
            command_name(command),
            status="user_error" if key else "error",
            error=key or original,
        )
        message = user_error_message(original, self.lang(interaction))
        if interaction.response.is_done():
            await interaction.followup.send(message, allowed_mentions=NO_PING)
        else:
            await interaction.response.send_message(message, ephemeral=True, allowed_mentions=NO_PING)

    # ── Aide ────────────────────────────────────────────────
    # Pas de guild_only : marche partout, même en message privé et sur un serveur pas encore configuré.
    @app_commands.command(
        name="help", description=_("How the bot works: getting started and list of commands.")
    )
    async def help(self, interaction: discord.Interaction) -> None:
        lang = self.lang(interaction)
        embed = build_help_embed(self.get_app_commands(), lang)
        await interaction.response.send_message(embed=embed, view=HelpView(lang), ephemeral=True)

    # ── Gestion des joueurs suivis ──────────────────────────
    @app_commands.guild_only()
    @app_commands.command(name="add", description=_("Track a LoL player, and link them to a Discord member."))
    @app_commands.rename(membre=_("member"))
    @app_commands.describe(riot_id=RIOT_ID_DESC, tag=TAG_DESC, membre=_("Discord member to link (optional)"))
    async def add(
        self,
        interaction: discord.Interaction,
        riot_id: str,
        tag: str | None = None,
        membre: discord.Member | None = None,
    ) -> None:
        """Suit un joueur et le lie à `membre`. Sans membre, un bouton permet à chacun de se lier lui-même."""
        assert interaction.guild_id is not None
        guild_id, member_id = interaction.guild_id, membre.id if membre else None
        riot_id, tag = self._full_riot_id(guild_id, riot_id, tag)
        # Avant de répondre « réfléchit… » : refus visible seulement par la personne, et sans requête à Riot.
        known = self.bot.db.find_player(riot_id, tag, guild_id)
        if known is None:  # déjà suivi : ouvert à tous, pour pouvoir lier son compte
            self._check_can_track(interaction)
            self._check_player_limit(guild_id)
        if member_id is not None:
            self._check_can_link(interaction, known, member_id)
        await interaction.response.defer(thinking=True)
        player = await self.bot.riot.get_player(riot_id, tag)
        lang = self.lang(interaction)
        tracked = self.bot.db.player_by_puuid(player.puuid, guild_id)
        if tracked is None:
            # Revérifié : le pseudo a pu changer de compte, et d'autres joueurs être ajoutés entre-temps.
            self._check_can_track(interaction)
            self._check_player_limit(guild_id)
            self.bot.db.add_player(player.riot_id, player.tag, player.puuid, guild_id)
        # Enregistré avec une autre casse : corrigé. Un nom vraiment différent est laissé à la boucle de
        # suivi, car celui de /add peut venir du cache et être plus ancien.
        elif tracked.ref.same_name(player):
            self.bot.db.rename_player(player.puuid, player.riot_id, player.tag)
        else:
            player = tracked.ref

        if member_id is not None:
            self._check_can_link(interaction, tracked, member_id)
            self.bot.db.link_discord(player.puuid, guild_id, member_id)
            key = "added_linked" if tracked is None else "linked"
        elif tracked is None:
            key = "added"
        else:
            member_id = tracked.discord_id
            key = "already_tracked" if member_id is None else "already_tracked_linked"
        message = t(lang, key, player=player.display, member=member_id)
        if member_id is None:
            await interaction.followup.send(message, view=ClaimView(player.puuid, lang))
        else:
            await interaction.followup.send(message, allowed_mentions=NO_PING)

    @app_commands.guild_only()
    @app_commands.command(name="remove", description=_("Stop tracking a player."))
    @app_commands.describe(riot_id=RIOT_ID_DESC, tag=TAG_OPTIONAL_DESC)
    async def remove(self, interaction: discord.Interaction, riot_id: str, tag: str | None = None) -> None:
        assert interaction.guild_id is not None
        self._check_can_track(interaction)
        riot_id, tag = self._full_riot_id(interaction.guild_id, riot_id, tag)
        player = self.bot.db.find_player(riot_id, tag, interaction.guild_id)
        shown = player.ref.display if player else f"{riot_id}#{tag}"  # nom exact plutôt que celui tapé
        key = "removed" if self.bot.db.remove_player(riot_id, tag, interaction.guild_id) else "not_in_list"
        await interaction.response.send_message(t(self.lang(interaction), key, player=shown))

    def _check_can_track(self, interaction: discord.Interaction) -> None:
        """Ajouter et retirer un joueur : ouverts à tous, sauf si le serveur les réserve (/settings)."""
        assert interaction.guild_id is not None
        if self.bot.db.get_option(interaction.guild_id, "managers_only") and not can_manage_guild(
            interaction
        ):
            raise UserFacingError("tracking_restricted")

    # ── Liaison avec les membres Discord ────────────────────
    @app_commands.guild_only()
    @app_commands.command(
        name="unlink", description=_("Unlink a tracked LoL account from its Discord member.")
    )
    @app_commands.describe(riot_id=RIOT_ID_DESC, tag=TAG_OPTIONAL_DESC)
    async def unlink(self, interaction: discord.Interaction, riot_id: str, tag: str | None = None) -> None:
        assert interaction.guild_id is not None
        player = self._tracked_player(interaction.guild_id, riot_id, tag)
        if player.discord_id is None:
            raise UserFacingError("not_linked", player=player.ref.display)
        if player.discord_id != interaction.user.id and not can_manage_guild(interaction):
            raise UserFacingError("unlink_forbidden", player=player.ref.display, member=player.discord_id)
        self.bot.db.link_discord(player.puuid, interaction.guild_id, None)
        await interaction.response.send_message(
            t(self.lang(interaction), "unlinked", player=player.ref.display, member=player.discord_id),
            allowed_mentions=NO_PING,
        )

    def _check_can_link(
        self, interaction: discord.Interaction, player: TrackedPlayer | None, member_id: int
    ) -> None:
        """On se lie soi-même ; lier quelqu'un d'autre ou reprendre un compte lié demande « Gérer le serveur »."""
        if can_manage_guild(interaction):
            return
        if member_id != interaction.user.id:
            raise UserFacingError("link_others_forbidden")
        if player is not None and player.discord_id not in (None, member_id):
            raise UserFacingError("already_linked", player=player.ref.display, member=player.discord_id)

    def _check_player_limit(self, guild_id: int) -> None:
        """Limite de joueurs suivis, avant d'en ajouter un."""
        limit, count = self.bot.max_players, len(self.bot.db.list_players(guild_id))
        if limit and count >= limit:
            raise UserFacingError("player_limit", count=count, limit=limit)

    @app_commands.guild_only()
    @app_commands.command(name="list", description=_("Show the tracked players."))
    async def list_players(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        players = self.bot.db.list_players(interaction.guild_id)
        if not players:
            await interaction.response.send_message(t(lang, "list_empty"))
            return
        unreachable = {puuid for puuid, reason in self.bot.db.stale_puuids().items() if reason}
        await interaction.response.send_message(embed=build_list_embed(players, lang, unreachable))

    @app_commands.guild_only()
    @app_commands.command(
        name="leaderboard", description=_("This week's leaderboard: who played and won the most games.")
    )
    @app_commands.rename(semaine=_("week"))
    @app_commands.describe(semaine=_("Week to show (current week by default)"))
    @app_commands.choices(
        semaine=[
            app_commands.Choice(name=_("This week"), value=0),
            app_commands.Choice(name=_("Last week"), value=1),
        ]
    )
    async def leaderboard(
        self, interaction: discord.Interaction, semaine: app_commands.Choice[int] | None = None
    ) -> None:
        assert interaction.guild_id is not None
        weeks_ago = semaine.value if semaine else 0
        week = Week.containing(datetime.now(TIMEZONE), weeks_ago=weeks_ago)
        db = self.bot.db
        results = db.results_between(interaction.guild_id, week.start, week.end)
        games = db.games_between(interaction.guild_id, week.start, week.end)
        lang = self.lang(interaction)
        title = t(lang, "leaderboard_current" if weeks_ago == 0 else "leaderboard_last")
        await interaction.response.defer(thinking=True)
        embeds, files = await build_week_cards(results, games, week, title, lang)
        await interaction.followup.send(**card_message(embeds, files))

    @app_commands.guild_only()
    @app_commands.command(
        name="recap", description=_("The server's 2026 recap: games, awards and final ranks.")
    )
    async def recap(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None
        guild_id, lang, db = interaction.guild_id, self.lang(interaction), self.bot.db
        progress = db.year_progress(guild_id, YEAR)
        if not progress:
            raise UserFacingError("list_empty")
        # Le récap se fait sans les joueurs incomplets (ajoutés depuis peu, introuvables), s'ils sont minoritaires.
        ready = {puuid for puuid, games in progress.items() if games is not None and not games[1]}
        missing = len(progress) - len(ready)
        players = [p.ref for p in db.list_players(guild_id) if p.puuid in ready]
        queues = QUEUE_RANKED_SOLO, QUEUE_RANKED_FLEX
        ranks = {p.puuid: tuple(db.season_rank(SEASON, p.puuid, q) for q in queues) for p in players}
        result = compute_recap(players, db.year_games(guild_id, YEAR_START, YEAR_END), ranks)
        if missing > len(ready) or (missing and not result.games):
            shares = [done / (done + left) if left else 1 for done, left in filter(None, progress.values())]
            percent = int(100 * sum(shares) / len(progress))
            raise UserFacingError("recap_not_ready", year=YEAR, percent=percent)
        if not result.games:
            raise UserFacingError("recap_empty", year=YEAR)
        await interaction.response.defer(thinking=True)
        embeds, files = await build_recap_cards(result, YEAR, lang, missing=missing)
        await interaction.followup.send(**card_message(embeds, files))

    @app_commands.guild_only()
    @app_commands.command(
        name="pronos", description=_("Prediction ranking: who sees wins and losses coming.")
    )
    async def pronos(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None
        predictors = ranking(self.bot.db.settled_predictions(interaction.guild_id))
        embed = build_predictions_embed(predictors, self.lang(interaction))
        await interaction.response.send_message(embed=embed, allowed_mentions=NO_PING)

    # ── Administration ──────────────────────────────────────
    @app_commands.guild_only()
    @app_commands.command(
        name="setup_channel",
        description=_("Use this channel for end-of-game alerts."),
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_channel(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None and interaction.channel_id is not None
        lang = self.lang(interaction)
        # Les réponses aux commandes slash s'affichent même dans un salon que le bot ne voit pas :
        # on vérifie qu'il pourra y poster lui-même les alertes.
        perms = interaction.app_permissions
        missing = [t(lang, f"perm_{name}") for name in ALERT_PERMISSIONS if not getattr(perms, name)]
        if missing:
            await interaction.response.send_message(
                t(lang, "channel_missing_perms", perms=", ".join(missing)), ephemeral=True
            )
            return
        if self.bot.db.saved_language(interaction.guild_id) is None:
            # Première configuration : les alertes automatiques parleront la langue de cette réponse.
            self.bot.db.set_language(interaction.guild_id, lang)
        self.bot.db.set_channel(interaction.guild_id, interaction.channel_id)
        text = t(lang, "channel_set", channel=interaction.channel_id)
        if not perms.manage_webhooks:  # facultatif : sans elle, les alertes partent sous le nom du bot
            text = f"{text}\n-# {t(lang, 'channel_webhooks_hint')}"
        await interaction.response.send_message(text)

    @app_commands.guild_only()
    @app_commands.command(
        name="setup_panel", description=_("Live panel: who is in game, and the server's ranking.")
    )
    @app_commands.rename(channel=_("channel"))
    @app_commands.describe(
        channel=_("Channel of the panel (this one by default)"),
        action=_("Post the panel (by default) or remove it"),
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name=_("Post the panel"), value="post"),
            app_commands.Choice(name=_("Remove the panel"), value="remove"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup_panel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        action: app_commands.Choice[str] | None = None,
    ) -> None:
        assert interaction.guild_id is not None and interaction.channel_id is not None
        guild_id, lang, db = interaction.guild_id, self.lang(interaction), self.bot.db
        if action is not None and action.value == "remove":
            old = db.get_panel(guild_id)
            if old is None:
                raise UserFacingError("panel_none")
            await interaction.response.defer(ephemeral=True, thinking=True)
            db.delete_panel(guild_id)  # d'abord : le cycle en cours ne doit pas le reposter
            deleted = await self.bot.panels.delete(old)
            await interaction.followup.send(t(lang, "panel_removed" if deleted else "panel_removed_by_hand"))
            return

        alerts = db.get_channel(guild_id)
        if alerts is None or self.bot.get_channel(alerts) is None:  # salon supprimé : serveur plus suivi
            raise UserFacingError("panel_needs_channel")
        target_id = interaction.channel_id if channel is None else channel.id
        target = self.bot.get_channel(target_id)
        if isinstance(target, discord.Thread):  # modifier un message n'empêche pas un fil de s'archiver
            raise UserFacingError("panel_no_thread")
        perms = interaction.app_permissions if channel is None else channel.permissions_for(channel.guild.me)
        missing = [t(lang, f"perm_{name}") for name in PANEL_PERMISSIONS if not getattr(perms, name)]
        if missing:
            raise UserFacingError("panel_missing_perms", channel=target_id, perms=", ".join(missing))
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if target is None:
                raise UserFacingError("panel_failed", channel=target_id)
            await self.bot.panels.post(guild_id, target)
        except discord.HTTPException as exc:
            logger.warning("Panneau refusé par Discord (serveur %s) : %s", guild_id, exc)
            raise UserFacingError("panel_failed", channel=target_id) from exc
        await interaction.followup.send(t(lang, "panel_set", channel=target_id))

    @app_commands.guild_only()
    @app_commands.command(name="language", description=_("Change the bot's language on this server."))
    @app_commands.rename(language=_("language"))
    @app_commands.describe(language=_("Language of the bot's messages"))
    @app_commands.choices(language=[app_commands.Choice(name=n, value=c) for c, n in LANGUAGES.items()])
    @app_commands.default_permissions(manage_guild=True)
    async def language(self, interaction: discord.Interaction, language: app_commands.Choice[str]) -> None:
        assert interaction.guild_id is not None
        self.bot.db.set_language(interaction.guild_id, language.value)
        await interaction.response.send_message(t(language.value, "language_set"))

    @app_commands.guild_only()
    @app_commands.command(name="settings", description=_("See or change the server's settings."))
    @app_commands.rename(setting=_("setting"), value=_("value"))
    @app_commands.describe(
        setting=_("Setting to change (empty: show them all)"), value=_("Turn the setting on or off")
    )
    @app_commands.choices(
        setting=[app_commands.Choice(name=name, value=key) for key, name in SETTING_NAMES.items()],
        value=[
            app_commands.Choice(name=_("On"), value="on"),
            app_commands.Choice(name=_("Off"), value="off"),
        ],
    )
    @app_commands.default_permissions(manage_guild=True)
    async def settings(
        self,
        interaction: discord.Interaction,
        setting: app_commands.Choice[str] | None = None,
        value: app_commands.Choice[str] | None = None,
    ) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        if setting is not None and value is not None:
            self.bot.db.set_option(interaction.guild_id, setting.value, value.value == "on")
            await interaction.response.send_message(
                f"✅ {self._setting_line(interaction.guild_id, setting.value, lang)}"
            )
            return
        lines = [f"• {self._setting_line(interaction.guild_id, name, lang)}" for name in GUILD_OPTIONS]
        await interaction.response.send_message(
            "\n".join([t(lang, "settings_title"), *lines, t(lang, "settings_hint")]), ephemeral=True
        )

    def _setting_line(self, guild_id: int, name: str, lang: str) -> str:
        state = t(lang, "settings_on" if self.bot.db.get_option(guild_id, name) else "settings_off")
        return t(lang, "settings_line", label=t(lang, f"setting_{name}"), state=state)

    @app_commands.guild_only()
    @app_commands.command(
        name="test_alert",
        description=_("Simulate an alert (to check how it looks)."),
    )
    @app_commands.rename(alerte=_("alert"))
    @app_commands.describe(
        riot_id=_("Riot name of the player (empty: made-up player)"),
        tag=TAG_OPTIONAL_DESC,
        alerte=_("Alert to simulate (end of game by default)"),
    )
    @app_commands.choices(
        alerte=[
            app_commands.Choice(name=_("End of game"), value="game"),
            app_commands.Choice(name=_("Defeat"), value="loss"),
            app_commands.Choice(name=_("Game with a friend"), value="duo"),
            app_commands.Choice(name=_("Pentakill"), value="penta"),
            app_commands.Choice(name=_("Game started"), value="live"),
            app_commands.Choice(name=_("Promotion (Gold → Platinum)"), value="tier_up"),
            app_commands.Choice(name=_("Demotion (Gold → Silver)"), value="tier_down"),
            app_commands.Choice(name=_("Division gained"), value="rank_up"),
            app_commands.Choice(name=_("Division lost"), value="rank_down"),
            app_commands.Choice(name=_("Goal reached"), value="goal"),
            app_commands.Choice(name=_("Goal almost reached"), value="goal_close"),
            app_commands.Choice(name=_("Tilt"), value="tilt"),
            app_commands.Choice(name=_("Session recap"), value="session"),
            app_commands.Choice(name=_("Daily LP recap"), value="daily_lp"),
            app_commands.Choice(name=_("Weekly leaderboard"), value="leaderboard"),
            app_commands.Choice(name=_("Daily goal check"), value="goals"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    async def test_alert(
        self,
        interaction: discord.Interaction,
        riot_id: str | None = None,
        tag: str | None = None,
        alerte: app_commands.Choice[str] | None = None,
    ) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        kind = alerte.value if alerte is not None else "game"
        if not riot_id:
            await interaction.response.defer(thinking=True)
            await self._send_example(interaction, t(lang, "test_alert_example"), kind, lang)
            return
        account = self._account(interaction, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self._player(account)
        # Lié à un membre : il est cité comme dans une vraie alerte.
        tracked = self.bot.db.player_by_puuid(player.puuid, interaction.guild_id)
        player = replace(player, discord_id=tracked.discord_id if tracked else None)
        if kind == "session":
            await self._test_session(interaction, player, lang)
            return
        if kind != "game":  # rien à reprendre chez Riot : l'alerte est fictive, mais au nom du joueur
            await self._send_example(interaction, t(lang, "test_alert_example"), kind, lang, player)
            return
        match_ids = await self.bot.riot.recent_match_ids(player.puuid, 1, COMMAND_CACHE_S)
        if not match_ids:
            notice = t(lang, "test_alert_no_game", player=player.display)
            await self._send_example(interaction, notice, kind, lang)
            return
        match = await self.bot.riot.get_match(match_ids[0])
        sender = await self._test_sender(interaction, player)
        embeds, files, view = await build_match_embed(match, [player], lang=lang)
        intro = alert_text(
            match, [player], self.bot.variants, interaction.guild_id, lang, signed=sender is not None
        )
        await self._send_test(interaction, sender, card_message(embeds, files, view, intro), lang)

    async def _test_sender(
        self, interaction: discord.Interaction, player: PlayerRef, icon_id: int | None = None
    ) -> Sender | None:
        """Comme une vraie alerte : au nom du joueur si le bot peut gérer les webhooks de ce salon."""
        channel = self.bot.get_channel(interaction.channel_id) if interaction.channel_id else None
        return await self.bot.senders.get(channel, [player], icon_id) if channel is not None else None

    async def _send_test(
        self,
        interaction: discord.Interaction,
        sender: Sender | None,
        message: dict[str, Any],
        lang: str,
    ) -> None:
        """L'alerte au nom du joueur, puis la réponse à la commande ; sinon l'alerte sert de réponse."""
        if sender is not None and await self.bot.senders.send(sender, "l'alerte de test", **message):
            await interaction.followup.send(t(lang, "test_alert_sent"))
            return
        await interaction.followup.send(**message)

    async def _send_example(
        self,
        interaction: discord.Interaction,
        notice: str,
        kind: str,
        lang: str,
        player: PlayerRef | None = None,
    ) -> None:
        """Alerte d'exemple (partie fictive, et joueur aussi par défaut), précédée d'une ligne qui le dit.

        `kind` : une des alertes de example_alerts.py.
        """
        assert interaction.guild_id is not None
        icon_id = EXAMPLE_ICON_ID if player is None else None
        ref = player or EXAMPLE_PLAYER
        sender = None if kind in SERVER_ALERTS else await self._test_sender(interaction, ref, icon_id)
        signed = sender is not None  # la ligne part alors à part, en réponse à la commande
        example = await build_example(
            kind, Context(ref, interaction.guild_id, self.bot.variants, lang, signed)
        )
        text = example.text
        if not signed:
            text = f"{notice}\n\n{text}" if text else notice
        message = card_message(example.embeds, example.files, example.view, text)
        if sender is not None and await self.bot.senders.send(sender, "l'alerte de test", **message):
            await interaction.followup.send(notice)
            return
        await interaction.followup.send(**message)

    async def _test_session(self, interaction: discord.Interaction, player: PlayerRef, lang: str) -> None:
        """Récap de la dernière session du joueur (même en cours), d'après ses parties chez Riot."""
        assert interaction.guild_id is not None
        matches = await self.bot.riot.get_recent_matches(player.puuid, TEST_SESSION_MATCHES, COMMAND_CACHE_S)
        sessions = split_sessions(games_from_matches(matches, player.puuid, COUNTED_QUEUES))
        if not sessions:
            notice = t(lang, "test_alert_no_game", player=player.display)
            await self._send_example(interaction, notice, "session", lang)
            return
        tracked = TrackedPlayer(player.riot_id, player.tag, player.puuid, interaction.guild_id, None)
        sender = await self._test_sender(interaction, player)
        embed, files = await build_session_card(
            tracked, sessions[-1], lang, self.bot.variants, signed=sender is not None
        )
        await self._send_test(interaction, sender, card_message([embed], files), lang)

    # ── Consultation ────────────────────────────────────────
    @app_commands.guild_only()
    @app_commands.command(name="history", description=_("Show a player's last 5 games."))
    @app_commands.describe(riot_id=RIOT_ID_OR_SELF_DESC, tag=TAG_OPTIONAL_DESC)
    async def history(
        self, interaction: discord.Interaction, riot_id: str | None = None, tag: str | None = None
    ) -> None:
        account = self._account(interaction, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self._player(account)
        with timed("build"):
            embeds, files, view = await load_history(self.bot.riot, player, self.lang(interaction))
        with timed("send"):
            await interaction.followup.send(**card_message(embeds, files, view))

    @app_commands.guild_only()
    @app_commands.command(name="profile", description=_("Show a player's full profile and stats."))
    @app_commands.describe(riot_id=RIOT_ID_OR_SELF_DESC, tag=TAG_OPTIONAL_DESC)
    async def profile(
        self, interaction: discord.Interaction, riot_id: str | None = None, tag: str | None = None
    ) -> None:
        account = self._account(interaction, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self._player(account)
        with timed("build"):
            embeds, files, view = await load_profile(
                self.bot.riot, self.bot.db, player, interaction.guild_id, self.lang(interaction)
            )
        with timed("send"):
            await interaction.followup.send(**card_message(embeds, files, view))

    @app_commands.guild_only()
    @app_commands.command(
        name="champion",
        description=_("Your stats on a champion compared to the average at your rank (lolalytics)."),
    )
    @app_commands.rename(rang=_("rank"))
    @app_commands.describe(
        champion=_("Champion (e.g. Ahri)"),
        riot_id=RIOT_ID_OR_SELF_DESC,
        tag=TAG_OPTIONAL_DESC,
        rang=_("Rank to compare with (empty: the player's rank)"),
    )
    @app_commands.choices(
        rang=[app_commands.Choice(name=_(tier.title()), value=tier) for tier in TIER_ORDER],
    )
    async def champion(
        self,
        interaction: discord.Interaction,
        champion: str,
        riot_id: str | None = None,
        tag: str | None = None,
        rang: app_commands.Choice[str] | None = None,
    ) -> None:
        champions = await embed_utils.get_champions()
        found = find_champion(champion, champions)
        if found is None:
            raise UserFacingError("champion_unknown", champion=champion)
        account = self._account(interaction, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self._player(account)
        with timed("build"):
            embed, files = await load_champion_comparison(
                self.bot.riot,
                self.bot.lolalytics,
                player,
                found,
                self.lang(interaction),
                tier=rang.value if rang else None,
            )
        with timed("send"):
            await interaction.followup.send(**card_message([embed], files))

    @champion.autocomplete("champion")
    async def _champion_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        found: list[Champion] = champion_choices(
            current, await embed_utils.get_champions(), AUTOCOMPLETE_LIMIT
        )
        return [app_commands.Choice(name=c.name, value=c.name) for c in found]

    @app_commands.guild_only()
    @app_commands.command(name="compare", description=_("Two players face to face."))
    @app_commands.rename(adversaire=_("opponent"))
    @app_commands.describe(
        adversaire=_("Riot name of the opponent (e.g. Faker or Faker#T1)"), riot_id=RIOT_ID_OR_SELF_DESC
    )
    async def compare(
        self, interaction: discord.Interaction, adversaire: str, riot_id: str | None = None
    ) -> None:
        # Pas de paramètre « tag » : il en faudrait deux. Il se met dans le nom (Faker#T1).
        accounts = (self._account(interaction, riot_id, None), self._account(interaction, adversaire, None))
        await interaction.response.defer(thinking=True)
        left, right = await asyncio.gather(*(self._player(account) for account in accounts))
        with timed("build"):
            embed, files = await load_comparison(self.bot.riot, left, right, self.lang(interaction))
        with timed("send"):
            await interaction.followup.send(**card_message([embed], files))

    @compare.autocomplete("adversaire")
    @compare.autocomplete("riot_id")
    async def _full_name_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """Joueurs suivis, avec leur tag."""
        if interaction.guild_id is None:
            return []
        names = [p.ref.display for p in self.bot.db.list_players(interaction.guild_id)]
        return [app_commands.Choice(name=n, value=n) for n in names if name_key(current) in name_key(n)][
            :AUTOCOMPLETE_LIMIT
        ]

    # ── Autocomplétion : joueurs suivis sur le serveur ─────
    @remove.autocomplete("riot_id")
    @add.autocomplete("riot_id")
    @unlink.autocomplete("riot_id")
    @history.autocomplete("riot_id")
    @profile.autocomplete("riot_id")
    @champion.autocomplete("riot_id")
    @GoalCommands.goal.autocomplete("riot_id")
    async def _riot_id_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        current, _tag = split_riot_id(current, None)
        names = dict.fromkeys(p.riot_id for p in self.bot.db.list_players(interaction.guild_id))
        return [app_commands.Choice(name=n, value=n) for n in names if name_key(current) in name_key(n)][
            :AUTOCOMPLETE_LIMIT
        ]

    @remove.autocomplete("tag")
    @add.autocomplete("tag")
    @unlink.autocomplete("tag")
    @history.autocomplete("tag")
    @profile.autocomplete("tag")
    @champion.autocomplete("tag")
    @GoalCommands.goal.autocomplete("tag")
    async def _tag_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        riot_id = name_key(split_riot_id(getattr(interaction.namespace, "riot_id", None) or "", None)[0])
        tags = dict.fromkeys(
            p.tag
            for p in self.bot.db.list_players(interaction.guild_id)
            if not riot_id or name_key(p.riot_id) == riot_id
        )
        return [app_commands.Choice(name=t, value=t) for t in tags if current.lower() in t.lower()][
            :AUTOCOMPLETE_LIMIT
        ]


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(CommandsCog(bot))
