"""Pronos : boutons sous l'alerte de début de partie, résultat dans l'alerte de fin, classement."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import discord

from i18n import DEFAULT_LANGUAGE, VariantPicker, t
from predictions import BLUE, RED, Predictor, SettledVote

from .utils import COLOR_INFO

if TYPE_CHECKING:
    from bot import BotDiff

logger = logging.getLogger("botdiff.embeds.predictions")

MAX_NAMES = 10  # membres cités par ligne dans l'alerte de fin
RANKING_SIZE = 10

# Choix proposés. Joueurs suivis dans la même équipe : win ou lose. Dans des équipes opposées : bleus ou rouges.
STYLES = {
    "win": discord.ButtonStyle.success,
    "lose": discord.ButtonStyle.danger,
    "blue": discord.ButtonStyle.primary,
    "red": discord.ButtonStyle.danger,
}


def _label(choice: str, count: int, lang: str) -> str:
    text = t(lang, f"prediction_{choice}")
    return f"{text} · {count}" if count else text


class PredictionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"prono:(?P<game_id>\d+):(?P<team_id>\d+):(?P<choice>win|lose|blue|red)",
):
    """Persistant : la partie et l'équipe choisie sont dans le custom_id."""

    def __init__(self, game_id: int, team_id: int, choice: str, lang: str = DEFAULT_LANGUAGE) -> None:
        super().__init__(
            discord.ui.Button(
                label=_label(choice, 0, lang),
                style=STYLES[choice],
                custom_id=f"prono:{game_id}:{team_id}:{choice}",
            )
        )
        self.game_id = game_id
        self.team_id = team_id
        self.choice = choice

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /
    ) -> PredictionButton:
        return cls(int(match["game_id"]), int(match["team_id"]), match["choice"])

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: BotDiff = interaction.client  # type: ignore[assignment]
        lang = bot.language_for(interaction)
        db, guild_id, user_id = bot.db, interaction.guild_id, interaction.user.id
        if guild_id is None:
            return
        if not db.predictions_open(guild_id, self.game_id):
            reply = t(lang, "prediction_closed")
        elif any(p.live_game_id == self.game_id for p in db.players_linked_to(guild_id, user_id)):
            reply = t(lang, "prediction_own_game")  # sinon, on pourrait voter contre soi et perdre exprès
        elif not db.add_prediction(guild_id, self.game_id, user_id, self.team_id):
            reply = t(lang, "prediction_already")
        else:
            await self._show_counts(interaction, db.prediction_counts(guild_id, self.game_id), lang)
            reply = t(lang, "prediction_saved", choice=t(lang, f"prediction_{self.choice}"))
        if interaction.response.is_done():
            await interaction.followup.send(reply, ephemeral=True)
        else:
            await interaction.response.send_message(reply, ephemeral=True)

    async def _show_counts(self, interaction: discord.Interaction, counts: dict[int, int], lang: str) -> None:
        """Met à jour le nombre de votes sur les boutons. Le vote est déjà enregistré : un échec est sans gravité."""
        view = self.view
        if view is None:
            return
        for item in view.walk_children():
            if isinstance(item, discord.ui.MediaGallery):
                # L'image est déjà jointe au message : on la cite par son nom, son adresse Discord expire.
                for media in item.items:
                    if media.media.url.startswith("http"):
                        media.media = f"attachment://{urlsplit(media.media.url).path.rsplit('/', 1)[-1]}"
                continue
            button = item.item if isinstance(item, discord.ui.DynamicItem) else item
            found = self.template.fullmatch(getattr(button, "custom_id", None) or "")
            if found:
                button.label = _label(found["choice"], counts.get(int(found["team_id"]), 0), lang)
        view.stop()  # les boutons sont persistants : discord.py n'a pas à garder cette vue en mémoire
        try:
            await interaction.response.edit_message(view=view)
        except discord.HTTPException as exc:
            logger.warning("Nombre de votes non affiché (partie %s) : %s", self.game_id, exc)


def prediction_view(game_id: int, teams: set[int], lang: str = DEFAULT_LANGUAGE) -> discord.ui.View | None:
    """Boutons de vote ; `teams` : équipes des joueurs suivis (voir predictions.predictable_teams)."""
    if not teams:
        return None
    if len(teams) > 1:
        choices = ((BLUE, "blue"), (RED, "red"))
    else:
        (team,) = teams
        choices = ((team, "win"), (RED if team == BLUE else BLUE, "lose"))
    view = discord.ui.View(timeout=None)
    for team_id, choice in choices:
        view.add_item(PredictionButton(game_id, team_id, choice, lang))
    return view


def _names(votes: list[SettledVote]) -> str:
    names = ", ".join(f"<@{vote.user_id}>" for vote in votes[:MAX_NAMES])
    return f"{names}, +{len(votes) - MAX_NAMES}" if len(votes) > MAX_NAMES else names


def prediction_result_text(
    votes: list[SettledVote],
    winner: int,
    teams: set[int],
    picker: VariantPicker,
    guild_id: int,
    lang: str = DEFAULT_LANGUAGE,
) -> str:
    """Qui a voté quoi, et une phrase selon le résultat ; vide si personne n'a voté.

    `teams` : équipes des joueurs suivis, comme pour les boutons de vote.
    """
    groups = {True: [v for v in votes if v.right], False: [v for v in votes if not v.right]}
    upset = len(groups[False]) > len(groups[True])
    lines = []
    for right, voters in groups.items():
        if not voters:
            continue
        team = winner if right else RED if winner == BLUE else BLUE
        outcome = "right" if right else "wrong"
        if len(teams) > 1:
            choice, key = "blue" if team == BLUE else "red", f"prediction_side_{outcome}"
        else:
            choice = "win" if team in teams else "lose"
            key = f"prediction_{choice}_{outcome}"
        comment = picker.pick(guild_id, lang, "prediction_upset" if right and upset else key)
        label = t(lang, f"prediction_{choice}").lower()
        points = voters[0].points
        line = f"prediction_{outcome}"
        lines.append(t(lang, line, choice=label, names=_names(voters), points=points, comment=comment))
    return "\n".join(lines)


def build_predictions_embed(predictors: list[Predictor], lang: str = DEFAULT_LANGUAGE) -> discord.Embed:
    lines = [
        t(
            lang,
            "predictions_line",
            place=place,
            member=f"<@{p.user_id}>",
            points=p.points,
            right=p.right,
            total=p.total,
            rate=round(p.rate * 100),
            streak=p.best_streak,
        )
        for place, p in enumerate(predictors[:RANKING_SIZE], start=1)
    ]
    return discord.Embed(
        title=t(lang, "predictions_title"),
        description="\n".join(lines) or t(lang, "predictions_empty"),
        color=COLOR_INFO,
    )
