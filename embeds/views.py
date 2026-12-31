"""Boutons des alertes de fin de partie et de /add.

Les boutons Profil, Détails et « C'est mon compte » sont persistants (DynamicItem) : toute l'information
nécessaire est dans leur custom_id, ils fonctionnent donc après un redémarrage.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import discord

from i18n import DEFAULT_LANGUAGE, t
from models import PlayerRef

from .message import card_message
from .utils import dpm_url

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.embeds.views")


class ProfileButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"profile:(?P<puuid>[A-Za-z0-9_-]+)",
):
    def __init__(self, puuid: str, lang: str = DEFAULT_LANGUAGE, name: str = "") -> None:
        super().__init__(
            discord.ui.Button(
                label=name or t(lang, "button_profile"),
                style=discord.ButtonStyle.secondary,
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
        await interaction.followup.send(**card_message(embeds, files, view))


class MatchDetailsButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"details:(?P<match_id>[A-Za-z0-9]+_\d+)",
):
    def __init__(self, match_id: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(
            discord.ui.Button(
                label=t(lang, "button_details"),
                style=discord.ButtonStyle.secondary,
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
        from .match import build_team_details_card

        bot: BotDiff = interaction.client  # type: ignore[assignment]
        lang = bot.language_for(interaction)
        if self.match_id == EXAMPLE_MATCH_ID:  # alerte d'exemple de /test_alert : partie inconnue de Riot
            await interaction.response.defer(thinking=True)
            tracked = {EXAMPLE_PLAYER.puuid: EXAMPLE_PLAYER.riot_id}
            embed, files = await build_team_details_card(EXAMPLE_MATCH, tracked, lang)
            await interaction.followup.send(**card_message([embed], files))
            return
        try:
            match = await bot.riot.get_match(self.match_id)
        except Exception as exc:
            logger.exception("Impossible de charger le match %s", self.match_id)
            await interaction.response.send_message(user_error_message(exc, lang), ephemeral=True)
            return

        await interaction.response.defer(thinking=True)
        tracked = {}
        if interaction.guild_id is not None:
            tracked = {p.puuid: p.riot_id for p in bot.db.list_players(interaction.guild_id)}
        embed, files = await build_team_details_card(match, tracked, lang)
        await interaction.followup.send(**card_message([embed], files))


class ClaimButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"claim:(?P<puuid>[A-Za-z0-9_-]+)",
):
    """« C'est mon compte », sous /add : lie le compte à la personne qui clique."""

    def __init__(self, puuid: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(
            discord.ui.Button(
                label=t(lang, "button_claim"),
                emoji="🙋",
                style=discord.ButtonStyle.primary,
                custom_id=f"claim:{puuid}",
            )
        )
        self.puuid = puuid

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /
    ) -> ClaimButton:
        return cls(match["puuid"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from services import UserFacingError, user_error_message

        bot: BotDiff = interaction.client  # type: ignore[assignment]
        guild_id, user_id = interaction.guild_id, interaction.user.id
        if guild_id is None:
            return
        lang, no_ping = bot.language_for(interaction), discord.AllowedMentions.none()
        player = bot.db.player_by_puuid(bot.db.current_puuid(self.puuid), guild_id)
        if player is None:  # retiré depuis
            error = UserFacingError("claim_not_tracked")
        elif player.discord_id not in (None, user_id):  # même pour un gestionnaire : /add sert à réattribuer
            error = UserFacingError("already_linked", player=player.ref.display, member=player.discord_id)
        else:
            bot.db.link_discord(player.puuid, guild_id, user_id)
            text = t(lang, "linked", player=player.ref.display, member=user_id)
            await interaction.response.edit_message(content=text, view=None, allowed_mentions=no_ping)
            return
        message = user_error_message(error, lang)
        await interaction.response.send_message(message, ephemeral=True, allowed_mentions=no_ping)


class ClaimView(discord.ui.View):
    def __init__(self, puuid: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(timeout=None)
        self.add_item(ClaimButton(puuid, lang))


class MatchDetailsView(discord.ui.View):
    """Profil, Détails et lien DPM.LOL. À plusieurs : un bouton au nom de chacun, et Détails
    (le lien DPM.LOL est dans le profil)."""

    def __init__(self, match_id: str, players: list[PlayerRef], lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(timeout=None)
        alone = len(players) == 1
        for player in players:
            self.add_item(ProfileButton(player.puuid, lang, name="" if alone else player.riot_id))
        if match_id:
            self.add_item(MatchDetailsButton(match_id, lang))
        if alone:
            url = dpm_url(players[0].riot_id, players[0].tag)
            self.add_item(discord.ui.Button(label="DPM.LOL", url=url, style=discord.ButtonStyle.link))
