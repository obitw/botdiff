"""Boutons des alertes de fin de partie.

Les boutons Profil et Détails sont persistants (DynamicItem) : toute l'information
nécessaire est dans leur custom_id, ils fonctionnent donc après un redémarrage.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import discord

from i18n import DEFAULT_LANGUAGE, t
from models import PlayerRef

from .utils import dpm_url

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.embeds.views")


class ProfileButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"profile:(?P<puuid>[A-Za-z0-9_-]+)",
):
    def __init__(self, puuid: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(
            discord.ui.Button(
                label=t(lang, "button_profile"),
                style=discord.ButtonStyle.secondary,
                emoji="👤",
                custom_id=f"profile:{puuid}",
            )
        )
        self.puuid = puuid

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /
    ) -> ProfileButton:
        return cls(match["puuid"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from services import load_profile, player_from_puuid, user_error_message

        bot: BotDiff = interaction.client  # type: ignore[assignment]
        lang = bot.language_for(interaction)
        await interaction.response.defer(thinking=True)
        try:
            player = await player_from_puuid(bot.riot, bot.db.current_puuid(self.puuid))
            embeds, files, view = await load_profile(bot.riot, bot.db, player, interaction.guild_id, lang)
        except Exception as exc:
            logger.exception("Erreur du bouton Profil")
            await interaction.followup.send(user_error_message(exc, lang))
            return
        await interaction.followup.send(
            content=t(lang, "stalking", user=interaction.user.mention),
            embeds=embeds,
            files=files,
            view=view,
        )


class MatchDetailsButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"details:(?P<match_id>[A-Za-z0-9]+_\d+)",
):
    def __init__(self, match_id: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(
            discord.ui.Button(
                label=t(lang, "button_details"),
                style=discord.ButtonStyle.secondary,
                emoji="📊",
                custom_id=f"details:{match_id}",
            )
        )
        self.match_id = match_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /
    ) -> MatchDetailsButton:
        return cls(match["match_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from services import user_error_message

        from .example import EXAMPLE_MATCH, EXAMPLE_MATCH_ID, EXAMPLE_PLAYER
        from .match import build_team_details_embed

        bot: BotDiff = interaction.client  # type: ignore[assignment]
        lang = bot.language_for(interaction)
        if self.match_id == EXAMPLE_MATCH_ID:  # alerte d'exemple de /test_alert : partie inconnue de Riot
            await interaction.response.send_message(
                content=t(lang, "calculator", user=interaction.user.mention),
                embed=build_team_details_embed(EXAMPLE_MATCH, {EXAMPLE_PLAYER.puuid}, lang),
            )
            return
        try:
            match = await bot.riot.get_match(self.match_id)
        except Exception as exc:
            logger.exception("Impossible de charger le match %s", self.match_id)
            await interaction.response.send_message(user_error_message(exc, lang), ephemeral=True)
            return

        tracked: set[str] = set()
        if interaction.guild_id is not None:
            tracked = {p.puuid for p in bot.db.list_players(interaction.guild_id)}
        await interaction.response.send_message(
            content=t(lang, "calculator", user=interaction.user.mention),
            embed=build_team_details_embed(match, tracked, lang),
        )


class MatchDetailsView(discord.ui.View):
    """Profil (un par joueur suivi), Détails, puis liens DPM.LOL."""

    def __init__(self, match_id: str, players: list[PlayerRef], lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(timeout=None)
        for player in players:
            self.add_item(ProfileButton(player.puuid, lang))
        if match_id:
            self.add_item(MatchDetailsButton(match_id, lang))
        for player in players:
            self.add_item(
                discord.ui.Button(
                    label="DPM.LOL",
                    url=dpm_url(player.riot_id, player.tag),
                    style=discord.ButtonStyle.link,
                )
            )
