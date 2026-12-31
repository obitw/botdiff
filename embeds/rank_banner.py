"""Bannière d'un changement de tier (ex : Silver → Gold)."""

from __future__ import annotations

import asyncio
import io

from ranks import Rank, short_label

from . import draw, images
from .rank_animation import Side, animate

EDGE_COLOR = (255, 215, 0)


async def build_rank_change_image(old: Rank, new: Rank, promoted: bool, lang: str) -> io.BytesIO | None:
    """WebP animé, ou None si un emblème est introuvable."""
    sides = []
    for rank in (old, new):
        emblem = images.rank_emblem(rank.tier)
        if emblem is None:
            return None
        color = draw.TIER_COLORS.get(rank.tier.upper(), draw.WHITE)
        sides.append(Side(short_label(rank, lang), emblem, color))
    # Quelques secondes de dessin : dans un fil à part, pour que le bot continue à répondre.
    return await asyncio.to_thread(animate, sides[0], sides[1], promoted, EDGE_COLOR)
