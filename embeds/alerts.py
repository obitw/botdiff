"""Alertes animées, avec leur phrase : changement de tier (ex : Silver → Gold), objectif atteint et tilt."""

from __future__ import annotations

import discord

from i18n import t
from ranks import Rank, short_label

from . import draw, images
from .animation import animated_card
from .highlights import animate_tilt
from .rank_animation import Side, animate_goal, animate_rank_change

EDGE_COLOR = (255, 215, 0)
TILT_COLOR = draw.LOSS

type Cards = tuple[list[discord.Embed], list[discord.File]]


def _side(rank: Rank, lang: str) -> Side | None:
    emblem = images.rank_emblem(rank.tier)
    if emblem is None:
        return None
    return Side(short_label(rank, lang), emblem, draw.TIER_COLORS.get(rank.tier.upper(), draw.WHITE))


async def build_rank_change_card(
    text: str, old: Rank, new: Rank, promoted: bool, lang: str, champion: str | None = None
) -> Cards:
    """`champion` : celui de la partie qui a fait changer le rang. Rien si un emblème manque : la phrase part seule."""
    before, after = _side(old, lang), _side(new, lang)
    if before is None or after is None:
        return [], []
    art = await images.champion_art(champion)
    return await animated_card(
        text, "rank_change", lambda: animate_rank_change(before, after, promoted, EDGE_COLOR, art)
    )


async def build_goal_reached_card(text: str, target: Rank, lang: str, champion: str | None = None) -> Cards:
    side = _side(target, lang)
    if side is None:
        return [], []
    title, art = t(lang, "goal_reached_title"), await images.champion_art(champion)
    return await animated_card(text, "goal_reached", lambda: animate_goal(side, title, EDGE_COLOR, art))


async def build_tilt_card(text: str, count: int, lang: str) -> Cards:
    letter, caption = t(lang, "tilt_loss"), t(lang, "lose_streak", count=count)
    return await animated_card(text, "tilt", lambda: animate_tilt(letter, caption, count, TILT_COLOR))
