"""Commandes slash."""

from __future__ import annotations

import logging
import math
import time
from datetime import datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.app_commands import locale_str as _
from discord.ext import commands

from database import GUILD_OPTIONS, TrackedPlayer
from embeds import utils as embed_utils
from embeds.example import build_example_alert, build_example_session
from embeds.goals import build_goals_embed
from embeds.help import HelpView, build_help_embed
from embeds.leaderboard import build_week_embeds
from embeds.match import build_match_embed, intro_key
from embeds.players import build_list_embed
from embeds.session import build_session_embed
from embeds.utils import Champion, champion_choices, find_champion
from goals import (
    DIVISIONS,
    GOAL_TIERS,
    LP_PER_WIN,
    Goal,
    Progress,
    evaluate,
    parse_deadline,
    player_rank,
    rank_label,
    set_comment_key,
    target_label,
    total_lp,
)
from i18n import LANGUAGES, format_day, plural, t
from leaderboard import COUNTED_QUEUES, TIMEZONE, Week
from models import PlayerRef, name_key, split_riot_id
from ranks import APEX_TIERS, TIER_ORDER, Rank, find_solo_queue
from riot_api import RiotAPIError
from services import (
    COMMAND_CACHE_S,
    UserFacingError,
    load_champion_comparison,
    load_history,
    load_profile,
    user_error_message,
)
from sessions import games_from_matches, split_sessions

if TYPE_CHECKING:
    from bot import BotDiff

from audit import command_name, log_command, timed  # noqa: E402

logger = logging.getLogger("botdiff.commands")

AUTOCOMPLETE_LIMIT = 25  # maximum imposé par Discord
TEST_SESSION_MATCHES = 10  # parties lues chez Riot pour /test_alert alert:Session recap
# Ce qu'il faut au bot pour poster les alertes (texte, embeds, cartes en image).
ALERT_PERMISSIONS = ("view_channel", "send_messages", "embed_links", "attach_files")

# Textes des commandes : en anglais, traduits pour les clients Discord en français (i18n.CommandTranslator).
RIOT_ID_DESC = _("Riot name of the player (e.g. Faker or Faker#T1)")
TAG_DESC = _("Tagline, e.g. T1 (empty if already in the name: Faker#T1)")
RIOT_ID_OR_SELF_DESC = _("Riot name of the player (empty: your linked account)")
TAG_OPTIONAL_DESC = _("Tagline (optional if the name is tracked and unique on the server)")
MEMBER_DESC = _("Discord member to link (defaults to you)")

# Noms des réglages de /settings (clés de database.GUILD_OPTIONS).
SETTING_NAMES = {
    "managers_only": _("Only managers can add and remove players"),
    "live_alerts": _("Game started alerts"),
}

# Les messages citent des membres sans les notifier.
NO_PING = discord.AllowedMentions.none()


def _can_manage_guild(interaction: discord.Interaction) -> bool:
    permissions = getattr(interaction, "permissions", None)
    return bool(permissions and permissions.manage_guild)


class CommandsCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot

    def lang(self, interaction: discord.Interaction) -> str:
        return self.bot.language_for(interaction)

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
    @app_commands.command(name="add", description=_("Track a LoL player."))
    @app_commands.rename(membre=_("member"))
    @app_commands.describe(riot_id=RIOT_ID_DESC, tag=TAG_DESC, membre=_("Discord member to link (optional)"))
    async def add(
        self,
        interaction: discord.Interaction,
        riot_id: str,
        tag: str | None = None,
        membre: discord.Member | None = None,
    ) -> None:
        assert interaction.guild_id is not None
        riot_id, tag = self._full_riot_id(interaction.guild_id, riot_id, tag)
        await self._track(interaction, riot_id, tag, membre.id if membre else None)

    async def _track(
        self, interaction: discord.Interaction, riot_id: str, tag: str, member_id: int | None
    ) -> None:
        """Suit un joueur (/add, ou /link d'un compte pas encore suivi) et le lie à un membre s'il y en a un."""
        assert interaction.guild_id is not None
        self._check_can_track(interaction)
        if member_id is not None:
            self._check_can_link(interaction, None, member_id)
        # Avant de répondre « réfléchit… » : refus visible seulement par la personne, et sans requête à Riot.
        self._check_player_limit(interaction.guild_id, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self.bot.riot.get_player(riot_id, tag)
        lang = self.lang(interaction)
        tracked = self.bot.db.player_by_puuid(player.puuid, interaction.guild_id)
        if tracked is None:
            # Revérifié : d'autres joueurs ont pu être ajoutés pendant la recherche du compte.
            self._check_player_limit(interaction.guild_id, player.riot_id, player.tag)
            self.bot.db.add_player(player.riot_id, player.tag, player.puuid, interaction.guild_id)
            message = t(lang, "added", player=player.display)
        else:
            # Enregistré avec une autre casse : corrigé. Un nom vraiment différent est laissé à la boucle de
            # suivi, car celui de /add peut venir du cache et être plus ancien.
            if tracked.ref.same_name(player):
                self.bot.db.rename_player(player.puuid, player.riot_id, player.tag)
            else:
                player = tracked.ref
            message = t(lang, "already_tracked", player=player.display)
        if member_id is not None:
            self._check_can_link(interaction, tracked, member_id)
            self.bot.db.link_discord(player.puuid, interaction.guild_id, member_id)
            message += "\n" + t(lang, "linked_to", member=member_id)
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
        """/add et /remove : ouverts à tous, sauf si le serveur les réserve (/settings)."""
        assert interaction.guild_id is not None
        if self.bot.db.get_option(interaction.guild_id, "managers_only") and not _can_manage_guild(
            interaction
        ):
            raise UserFacingError("tracking_restricted")

    # ── Liaison avec les membres Discord ────────────────────
    @app_commands.guild_only()
    @app_commands.command(
        name="link", description=_("Link a LoL account to a Discord member (tracks it if needed).")
    )
    @app_commands.rename(membre=_("member"))
    @app_commands.describe(riot_id=RIOT_ID_DESC, tag=TAG_OPTIONAL_DESC, membre=MEMBER_DESC)
    async def link(
        self,
        interaction: discord.Interaction,
        riot_id: str,
        tag: str | None = None,
        membre: discord.Member | None = None,
    ) -> None:
        assert interaction.guild_id is not None
        member_id = (membre or interaction.user).id
        riot_id, tag = self._full_riot_id(interaction.guild_id, riot_id, tag)
        player = self.bot.db.find_player(riot_id, tag, interaction.guild_id)
        if player is None:
            await self._track(interaction, riot_id, tag, member_id)
            return
        self._check_can_link(interaction, player, member_id)
        self.bot.db.link_discord(player.puuid, interaction.guild_id, member_id)
        await interaction.response.send_message(
            t(self.lang(interaction), "linked", player=player.ref.display, member=member_id),
            allowed_mentions=NO_PING,
        )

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
        if player.discord_id != interaction.user.id and not _can_manage_guild(interaction):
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
        if _can_manage_guild(interaction):
            return
        if member_id != interaction.user.id:
            raise UserFacingError("link_others_forbidden")
        if player is not None and player.discord_id not in (None, member_id):
            raise UserFacingError("already_linked", player=player.ref.display, member=player.discord_id)

    def _check_player_limit(self, guild_id: int, riot_id: str, tag: str) -> None:
        """Limite de joueurs suivis. Un joueur déjà suivi passe : /add répond alors qu'il l'est déjà."""
        limit, count = self.bot.max_players, len(self.bot.db.list_players(guild_id))
        if limit and count >= limit and self.bot.db.find_player(riot_id, tag, guild_id) is None:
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
        await interaction.response.send_message(embeds=build_week_embeds(results, games, week, title, lang))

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
        await interaction.response.send_message(t(lang, "channel_set", channel=interaction.channel_id))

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
        description=_("Simulate an end-of-game alert (to check how it looks)."),
    )
    @app_commands.rename(alerte=_("alert"))
    @app_commands.describe(
        riot_id=_("Riot name of the player (empty: example with a made-up game)"),
        tag=TAG_OPTIONAL_DESC,
        alerte=_("Alert to simulate (end of game by default)"),
    )
    @app_commands.choices(
        alerte=[
            app_commands.Choice(name=_("End of game"), value="game"),
            app_commands.Choice(name=_("Session recap"), value="session"),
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
        session = alerte is not None and alerte.value == "session"
        if not riot_id:
            await interaction.response.defer(thinking=True)
            await self._send_example(interaction, t(lang, "test_alert_example"), session, lang)
            return
        account = self._account(interaction, riot_id, tag)
        await interaction.response.defer(thinking=True)
        player = await self._player(account)
        if session:
            await self._test_session(interaction, player, lang)
            return
        match_ids = await self.bot.riot.recent_match_ids(player.puuid, 1, COMMAND_CACHE_S)
        if not match_ids:
            notice = t(lang, "test_alert_no_game", player=player.display)
            await self._send_example(interaction, notice, False, lang)
            return
        match = await self.bot.riot.get_match(match_ids[0])
        embeds, files, view = await build_match_embed(match, [player], lang=lang)
        await interaction.followup.send(
            content=self.bot.variants.pick(
                interaction.guild_id, lang, intro_key(match, [player.puuid]), names=f"**{player.display}**"
            ),
            embeds=embeds,
            files=files,
            view=view,
        )

    async def _send_example(
        self, interaction: discord.Interaction, notice: str, session: bool, lang: str
    ) -> None:
        """Alerte d'exemple (joueur et partie fictifs, sans appel à Riot), précédée d'une ligne qui le dit."""
        assert interaction.guild_id is not None
        if session:
            embed = build_example_session(interaction.guild_id, self.bot.variants, lang)
            await interaction.followup.send(notice, embed=embed)
            return
        intro, embeds, files, view = await build_example_alert(interaction.guild_id, self.bot.variants, lang)
        await interaction.followup.send(f"{notice}\n\n{intro}", embeds=embeds, files=files, view=view)

    async def _test_session(self, interaction: discord.Interaction, player: PlayerRef, lang: str) -> None:
        """Récap de la dernière session du joueur (même en cours), d'après ses parties chez Riot."""
        assert interaction.guild_id is not None
        matches = await self.bot.riot.get_recent_matches(player.puuid, TEST_SESSION_MATCHES, COMMAND_CACHE_S)
        sessions = split_sessions(games_from_matches(matches, player.puuid, COUNTED_QUEUES))
        if not sessions:
            notice = t(lang, "test_alert_no_game", player=player.display)
            await self._send_example(interaction, notice, True, lang)
            return
        tracked = TrackedPlayer(player.riot_id, player.tag, player.puuid, interaction.guild_id, None)
        embed = build_session_embed(tracked, sessions[-1], lang, self.bot.variants)
        await interaction.followup.send(embed=embed)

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
            await interaction.followup.send(embeds=embeds, files=files, view=view)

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
            await interaction.followup.send(embeds=embeds, files=files, view=view)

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
            embed = await load_champion_comparison(
                self.bot.riot,
                self.bot.lolalytics,
                player,
                found,
                self.lang(interaction),
                tier=rang.value if rang else None,
            )
        with timed("send"):
            await interaction.followup.send(embed=embed)

    @champion.autocomplete("champion")
    async def _champion_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        found: list[Champion] = champion_choices(
            current, await embed_utils.get_champions(), AUTOCOMPLETE_LIMIT
        )
        return [app_commands.Choice(name=c.name, value=c.name) for c in found]

    # ── Objectifs de rang ───────────────────────────────────
    # Une seule commande avec une action, pour ne pas encombrer la liste des commandes de Discord.
    @app_commands.guild_only()
    @app_commands.command(name="goal", description=_("Rank goals: set yours and see where everyone stands."))
    @app_commands.rename(rang=_("rank"), division=_("division"), date_limite=_("deadline"))
    @app_commands.describe(
        action=_("What to do"),
        rang=_("Rank to reach (to set a goal)"),
        division=_("Division to reach (IV by default, ignored for Master)"),
        date_limite=_("Optional deadline, DD/MM/YYYY (e.g. 31/12/2026)"),
        riot_id=RIOT_ID_OR_SELF_DESC,
        tag=TAG_OPTIONAL_DESC,
    )
    @app_commands.choices(
        action=[
            app_commands.Choice(name=_("Set my goal"), value="set"),
            app_commands.Choice(name=_("See a goal"), value="show"),
            app_commands.Choice(name=_("Whole server"), value="all"),
            app_commands.Choice(name=_("Give up my goal"), value="remove"),
        ],
        rang=[app_commands.Choice(name=_(tier.title()), value=tier) for tier in GOAL_TIERS],
        division=[app_commands.Choice(name=_(d), value=d) for d in DIVISIONS],
    )
    async def goal(
        self,
        interaction: discord.Interaction,
        action: app_commands.Choice[str],
        rang: app_commands.Choice[str] | None = None,
        division: app_commands.Choice[str] | None = None,
        date_limite: str | None = None,
        riot_id: str | None = None,
        tag: str | None = None,
    ) -> None:
        assert interaction.guild_id is not None
        if action.value == "set":
            if rang is None:
                raise UserFacingError("goal_rank_missing")
            await self._goal_set(
                interaction, rang.value, division.value if division else None, date_limite, riot_id, tag
            )
        elif action.value == "show":
            await self._goal_show(interaction, riot_id, tag)
        elif action.value == "all":
            await self._goal_all(interaction)
        else:
            await self._goal_remove(interaction, riot_id, tag)

    async def _goal_set(
        self,
        interaction: discord.Interaction,
        tier: str,
        division: str | None,
        date_limite: str | None,
        riot_id: str | None,
        tag: str | None,
    ) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        player = self._goal_account(interaction, riot_id, tag)
        today = datetime.now(TIMEZONE).date()
        deadline = None
        if date_limite:
            try:
                deadline = parse_deadline(date_limite, today)
            except ValueError:
                raise UserFacingError("goal_bad_date") from None
            if deadline < today:
                raise UserFacingError("goal_past_date")
        target_division = "I" if tier in APEX_TIERS else (division or "IV")
        target = target_label(tier, target_division)

        await interaction.response.defer(thinking=True)
        entries = await self.bot.riot.league_entries(player.puuid, COMMAND_CACHE_S)
        solo = find_solo_queue(entries)
        current = Rank(solo["tier"], solo["rank"], solo.get("leaguePoints")) if solo else None
        if current is not None:
            self.bot.db.update_rank(
                player.puuid, interaction.guild_id, current.tier, current.division, current.lp
            )
        current_lp = total_lp(current)
        target_lp = total_lp(Rank(tier, target_division, 0))
        assert target_lp is not None
        if current is not None and current_lp is not None and current_lp >= target_lp:
            raise UserFacingError(
                "goal_already_there", player=player.ref.display, current=rank_label(current), target=target
            )

        self.bot.db.set_goal(
            player.puuid,
            interaction.guild_id,
            tier,
            target_division,
            current_lp,
            deadline.isoformat() if deadline else None,
            int(time.time()),
        )
        message = t(
            lang,
            "goal_set",
            player=player.ref.display,
            target=target,
            deadline=t(lang, "goal_set_deadline", date=format_day(lang, deadline)) if deadline else "",
            start=rank_label(current) if current else t(lang, "unranked"),
        )
        days_left = (deadline - today).days if deadline else None
        key = set_comment_key(current_lp, target_lp, days_left)
        comment = self.bot.variants.pick(
            interaction.guild_id,
            lang,
            key,
            target=target,
            current=rank_label(current) if current else t(lang, "unranked"),
            wins=plural(lang, math.ceil(max(target_lp - (current_lp or 0), 0) / LP_PER_WIN), "goal_win"),
            days=max(days_left or 1, 1),
        )
        await interaction.followup.send(f"{message}\n{comment}")

    async def _goal_show(
        self, interaction: discord.Interaction, riot_id: str | None, tag: str | None
    ) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        if riot_id:
            players = [self._tracked_player(interaction.guild_id, riot_id, tag)]
        else:
            players = self.bot.db.players_linked_to(interaction.guild_id, interaction.user.id)
            if not players:
                raise UserFacingError("goal_need_link")
        entries = self._goal_progress(interaction.guild_id, players)
        if not entries:
            if riot_id:
                raise UserFacingError("goal_none", player=players[0].ref.display)
            raise UserFacingError("goal_none_self")
        await interaction.response.send_message(
            embed=build_goals_embed(entries, None, lang, picker=self.bot.variants)
        )

    async def _goal_remove(
        self, interaction: discord.Interaction, riot_id: str | None, tag: str | None
    ) -> None:
        assert interaction.guild_id is not None
        player = self._goal_account(interaction, riot_id, tag)
        row = self.bot.db.get_goal(player.puuid, interaction.guild_id)
        if row is None:
            raise UserFacingError("goal_none", player=player.ref.display)
        goal = Goal.from_row(row)
        self.bot.db.delete_goal(player.puuid, interaction.guild_id)
        await interaction.response.send_message(
            t(
                self.lang(interaction),
                "goal_removed",
                player=player.ref.display,
                target=target_label(goal.target_tier, goal.target_division),
            )
        )

    async def _goal_all(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        entries = self._goal_progress(interaction.guild_id, self.bot.db.list_players(interaction.guild_id))
        if not entries:
            await interaction.response.send_message(t(lang, "goals_empty"))
            return
        await interaction.response.send_message(
            embed=build_goals_embed(entries, t(lang, "goals_title"), lang, picker=self.bot.variants)
        )

    def _goal_progress(
        self, guild_id: int, players: list[TrackedPlayer]
    ) -> list[tuple[TrackedPlayer, Progress]]:
        now = datetime.now(TIMEZONE)
        entries = []
        for player in players:
            row = self.bot.db.get_goal(player.puuid, guild_id)
            if row is not None:
                entries.append((player, evaluate(Goal.from_row(row), player_rank(player), now)))
        return entries

    def _goal_account(
        self, interaction: discord.Interaction, riot_id: str | None, tag: str | None
    ) -> TrackedPlayer:
        """Compte dont on modifie l'objectif : il doit être lié, à soi (ou « Gérer le serveur »)."""
        assert interaction.guild_id is not None
        if not riot_id:
            return self._own_account(interaction, "goal_need_link")
        player = self._tracked_player(interaction.guild_id, riot_id, tag)
        if player.discord_id is None:
            raise UserFacingError("goal_account_not_linked", player=player.ref.display)
        if player.discord_id != interaction.user.id and not _can_manage_guild(interaction):
            raise UserFacingError("goal_forbidden", player=player.ref.display, member=player.discord_id)
        return player

    def _account(
        self, interaction: discord.Interaction, riot_id: str | None, tag: str | None
    ) -> PlayerRef | tuple[str, str]:
        """Compte demandé : lié à l'utilisateur (sans pseudo) ou suivi ici, sinon (pseudo, tag) à demander à Riot."""
        assert interaction.guild_id is not None
        if not riot_id:
            return self._own_account(interaction, "no_linked_account").ref
        riot_id, tag = self._full_riot_id(interaction.guild_id, riot_id, tag)
        tracked = self.bot.db.find_player(riot_id, tag, interaction.guild_id)
        return tracked.ref if tracked else (riot_id, tag)

    async def _player(self, account: PlayerRef | tuple[str, str]) -> PlayerRef:
        """Joueur d'un compte trouvé par _account : demandé à Riot seulement s'il n'est pas suivi ici."""
        return account if isinstance(account, PlayerRef) else await self.bot.riot.get_player(*account)

    def _own_account(self, interaction: discord.Interaction, missing: str) -> TrackedPlayer:
        """Le seul compte lié à l'utilisateur ; `missing` : message s'il n'y en a pas."""
        assert interaction.guild_id is not None
        accounts = self.bot.db.players_linked_to(interaction.guild_id, interaction.user.id)
        if not accounts:
            raise UserFacingError(missing)
        if len(accounts) > 1:
            raise UserFacingError(
                "several_linked_accounts", players=", ".join(f"**{p.ref.display}**" for p in accounts)
            )
        return accounts[0]

    def _tracked_player(self, guild_id: int, riot_id: str, tag: str | None) -> TrackedPlayer:
        riot_id, tag = self._full_riot_id(guild_id, riot_id, tag)
        player = self.bot.db.find_player(riot_id, tag, guild_id)
        if player is None:
            raise UserFacingError("not_tracked", player=f"{riot_id}#{tag}")
        return player

    def _full_riot_id(self, guild_id: int, riot_id: str, tag: str | None) -> tuple[str, str]:
        """(pseudo, tag). Sans tag, ni dans « Pseudo#TAG » : celui du joueur suivi de ce pseudo s'il est le seul."""
        riot_id, tag = split_riot_id(riot_id, tag)
        if tag:
            return riot_id, tag
        tags = list(
            dict.fromkeys(
                p.tag for p in self.bot.db.list_players(guild_id) if name_key(p.riot_id) == name_key(riot_id)
            )
        )
        if len(tags) == 1:
            return riot_id, tags[0]
        if not tags:
            raise UserFacingError("tag_unknown", name=riot_id)
        raise UserFacingError("tag_ambiguous", name=riot_id, tags=", ".join(f"#{tag}" for tag in tags))

    # ── Autocomplétion : joueurs suivis sur le serveur ─────
    @remove.autocomplete("riot_id")
    @link.autocomplete("riot_id")
    @unlink.autocomplete("riot_id")
    @history.autocomplete("riot_id")
    @profile.autocomplete("riot_id")
    @champion.autocomplete("riot_id")
    @goal.autocomplete("riot_id")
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
    @link.autocomplete("tag")
    @unlink.autocomplete("tag")
    @history.autocomplete("tag")
    @profile.autocomplete("tag")
    @champion.autocomplete("tag")
    @goal.autocomplete("tag")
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
