"""Bannière d'un changement de tier (ex : Silver → Gold)."""

from __future__ import annotations

import asyncio
import io

from ranks import Rank, short_label

from . import draw, images
from .pictures import draw_rank_change

EDGE_COLOR = (255, 215, 0)


async def build_rank_change_image(old: Rank, new: Rank, promoted: bool, lang: str) -> io.BytesIO | None:
    """PNG, ou None si un emblème est introuvable."""
    sides = []
    for rank in (old, new):
        emblem = images.rank_emblem(rank.tier)
        if emblem is None:
            return None
        sides.append((short_label(rank, lang), emblem, draw.TIER_COLORS.get(rank.tier.upper(), draw.WHITE)))

    def render() -> io.BytesIO:
        img = draw_rank_change(sides[0], sides[1], promoted)
        draw.paint_edge(img, EDGE_COLOR)
        return draw.to_png(img)

    return await asyncio.to_thread(render)
