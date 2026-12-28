"""Bannière d'un changement de tier (ex : Silver → Gold)."""

from __future__ import annotations

import asyncio
import io

from ranks import Rank, short_label

from . import draw, images
from .pictures import draw_rank_change


async def build_rank_change_image(old: Rank, new: Rank, promoted: bool) -> io.BytesIO | None:
    """JPEG, ou None si un emblème est introuvable."""
    sides = []
    for rank in (old, new):
        emblem = images.rank_emblem(rank.tier)
        if emblem is None:
            return None
        sides.append((short_label(rank), emblem, draw.TIER_COLORS.get(rank.tier.upper(), draw.WHITE)))
    return await asyncio.to_thread(lambda: draw.to_jpeg(draw_rank_change(sides[0], sides[1], promoted)))
