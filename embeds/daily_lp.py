"""Embed du bilan LP du jour."""

from __future__ import annotations

from datetime import date

import discord

from daily_lp import DayLp
from i18n import DEFAULT_LANGUAGE, VariantPicker, format_day, t, variant_key

from . import draw
from .pictures import LpRow, draw_daily_lp
from .utils import COLOR_LOSS, COLOR_NEUTRAL, COLOR_WIN, signed_lp

MAX_LINES = 30


def build_daily_lp_embed(
    days: list[DayLp], day: date, guild_id: int, picker: VariantPicker, lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """`days` : au moins un joueur, du plus gros gain à la plus grosse perte (voir daily_lp.compute_day)."""
    total = sum(d.lp for d in days)
    if total == 0:
        comment = t(lang, "daily_lp_even")
    else:
        key = "daily_lp_up" if total > 0 else "daily_lp_down"
        key = variant_key(key, "group" if len(days) > 1 else None)
        comment = picker.pick(guild_id, lang, key, lp=abs(total))
    lines = [comment]  # il donne déjà le total du serveur
    for d in days[:MAX_LINES]:
        lines.append(
            t(
                lang,
                "daily_lp_line",
                player=d.ref.display,
                lp=signed_lp(d.lp),
                wins=d.wins,
                losses=d.losses,
            )
        )
    embed = discord.Embed(
        title=t(lang, "daily_lp_title", date=format_day(lang, day)),
        description="\n".join(lines),
        color=COLOR_WIN if total > 0 else COLOR_LOSS if total < 0 else COLOR_NEUTRAL,
    )
    embed.set_footer(text="Solo/Duo")
    return embed


async def build_daily_lp_card(
    days: list[DayLp], day: date, guild_id: int, picker: VariantPicker, lang: str = DEFAULT_LANGUAGE
) -> tuple[discord.Embed, list[discord.File]]:
    embed = build_daily_lp_embed(days, day, guild_id, picker, lang)
    assert embed.description is not None
    total = sum(d.lp for d in days)
    rows = [
        LpRow(d.ref.riot_id, t(lang, "record", wins=d.wins, losses=d.losses), d.lp, signed_lp(d.lp))
        for d in days[:MAX_LINES]
    ]
    return await draw.illustrate(
        embed,
        "daily_lp",
        lambda: draw_daily_lp(embed.title or "", total, signed_lp(total), rows),
        embed.description.split("\n")[0],
    )
