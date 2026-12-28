"""Embed du bilan LP du jour."""

from __future__ import annotations

from datetime import date

import discord

from daily_lp import DayLp
from i18n import DEFAULT_LANGUAGE, VariantPicker, format_day, t

from .utils import COLOR_LOSS, COLOR_NEUTRAL, COLOR_WIN

MAX_LINES = 30


def _signed(lp: int) -> str:
    return f"+{lp} LP" if lp > 0 else f"−{-lp} LP" if lp < 0 else "0 LP"


def build_daily_lp_embed(
    days: list[DayLp], day: date, guild_id: int, picker: VariantPicker, lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """`days` : au moins un joueur, du plus gros gain à la plus grosse perte (voir daily_lp.compute_day)."""
    total = sum(d.lp for d in days)
    if total == 0:
        comment = t(lang, "daily_lp_even")
    else:
        key = "daily_lp_up" if total > 0 else "daily_lp_down"
        comment = picker.pick(guild_id, lang, key, lp=abs(total))
    lines = [comment, ""]
    for d in days[:MAX_LINES]:
        lines.append(
            t(
                lang,
                "daily_lp_line",
                icon="📈" if d.lp > 0 else "📉" if d.lp < 0 else "➖",
                player=d.ref.display,
                lp=_signed(d.lp),
                wins=d.wins,
                losses=d.losses,
            )
        )
    if len(days) > 1:
        lines += ["", t(lang, "daily_lp_total", lp=_signed(total))]
    embed = discord.Embed(
        title=t(lang, "daily_lp_title", date=format_day(lang, day)),
        description="\n".join(lines),
        color=COLOR_WIN if total > 0 else COLOR_LOSS if total < 0 else COLOR_NEUTRAL,
    )
    embed.set_footer(text=t(lang, "daily_lp_footer"))
    return embed
