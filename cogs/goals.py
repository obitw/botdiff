"""Commande /goal : objectifs de rang (le calcul est dans goals.py, les alertes dans cogs/tracking.py)."""

from __future__ import annotations

import math
import time
from datetime import datetime

import discord
from discord import app_commands
from discord.app_commands import locale_str as _

from cogs.accounts import RIOT_ID_OR_SELF_DESC, TAG_OPTIONAL_DESC, AccountLookup, can_manage_guild
from database import TrackedPlayer
from embeds.goals import build_goals_card
from embeds.message import card_message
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
from i18n import format_day, plural, t
from leaderboard import TIMEZONE
from ranks import APEX_TIERS, Rank, find_solo_queue
from services import COMMAND_CACHE_S, UserFacingError


class GoalCommands(AccountLookup):
    """Incluse dans CommandsCog."""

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
        target = target_label(tier, target_division, lang)

        await interaction.response.defer(thinking=True)
        entries = await self.bot.riot.league_entries(player.puuid, COMMAND_CACHE_S)
        solo = find_solo_queue(entries)
        current = Rank(solo["tier"], solo["rank"], solo.get("leaguePoints")) if solo else None
        if current is not None:
            self.bot.db.update_rank(
                player.puuid, interaction.guild_id, current.tier, current.division, current.lp
            )
        else:  # rang de la saison d'avant : il ne compte plus
            self.bot.db.update_rank(player.puuid, interaction.guild_id, None, None)
        current_lp = total_lp(current)
        target_lp = total_lp(Rank(tier, target_division, 0))
        assert target_lp is not None
        if current is not None and current_lp is not None and current_lp >= target_lp:
            raise UserFacingError(
                "goal_already_there",
                player=player.ref.display,
                current=rank_label(current, lang),
                target=target,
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
        )
        days_left = (deadline - today).days if deadline else None
        key = set_comment_key(current_lp, target_lp, days_left)
        comment = self.bot.variants.pick(
            interaction.guild_id,
            lang,
            key,
            target=target,
            current=rank_label(current, lang) if current else t(lang, "unranked"),
            wins=plural(lang, math.ceil(max(target_lp - (current_lp or 0), 0) / LP_PER_WIN), "goal_win"),
            days=plural(lang, max(days_left or 1, 1), "goal_day"),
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
        await interaction.response.defer(thinking=True)
        embed, files = await build_goals_card(entries, None, lang, picker=self.bot.variants)
        await interaction.followup.send(**card_message([embed], files))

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
                target=target_label(goal.target_tier, goal.target_division, self.lang(interaction)),
            )
        )

    async def _goal_all(self, interaction: discord.Interaction) -> None:
        assert interaction.guild_id is not None
        lang = self.lang(interaction)
        entries = self._goal_progress(interaction.guild_id, self.bot.db.list_players(interaction.guild_id))
        if not entries:
            await interaction.response.send_message(t(lang, "goals_empty"))
            return
        await interaction.response.defer(thinking=True)
        embed, files = await build_goals_card(entries, t(lang, "goals_title"), lang, comment=False)
        await interaction.followup.send(**card_message([embed], files))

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
        if player.discord_id != interaction.user.id and not can_manage_guild(interaction):
            raise UserFacingError("goal_forbidden", player=player.ref.display, member=player.discord_id)
        return player
