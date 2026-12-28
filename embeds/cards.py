"""Carte d'une partie pour un joueur (alerte de fin de partie et historique)."""

from __future__ import annotations

import discord

from i18n import DEFAULT_LANGUAGE, has, t
from models import Match, Participant

from . import images, utils
from .utils import COLOR_LOSS, COLOR_REMAKE, COLOR_WIN, DDRAGON_CHAMPION_ICON

STREAK_DISPLAY_MIN = 3


def streak_text(streak: int, lang: str = DEFAULT_LANGUAGE) -> str | None:
    """« 4 victoires d'affilée », à partir de 3 parties ; None en dessous."""
    if streak >= STREAK_DISPLAY_MIN:
        return t(lang, "win_streak", count=streak)
    if streak <= -STREAK_DISPLAY_MIN:
        return t(lang, "lose_streak", count=-streak)
    return None


def format_score(score: float, lang: str = DEFAULT_LANGUAGE) -> str:
    """« 7,8/10 » / « 7.8/10 »."""
    text = f"{score:.1f}/10"
    return text.replace(".", ",") if lang == "fr" else text


async def build_game_card(
    match: Match,
    participant: Participant,
    image_name: str,
    *,
    streak: int = 0,
    lp_line: str = "",
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[discord.Embed, discord.File | None]:
    p = participant
    if match.is_remake(p):
        color, result = COLOR_REMAKE, "Remake"
    elif match.is_arena and has(f"arena_place_{p.placement}"):
        # Arène : la place compte plus que « victoire » (top 4) ou « défaite ».
        color, result = COLOR_WIN if p.win else COLOR_LOSS, t(lang, f"arena_place_{p.placement}")
    else:
        color, result = (COLOR_WIN, t(lang, "victory")) if p.win else (COLOR_LOSS, t(lang, "defeat"))

    # Pas d'emoji ici : la phrase au-dessus de la carte a déjà le sien.
    score = match.score(p)
    note = f" · {format_score(score, lang)}" if score is not None else ""
    lines = [f"### {p.champion} · {result}", f"**{p.kills} / {p.deaths} / {p.assists}**{note}"]
    lines += [line for line in (lp_line, streak_text(streak, lang)) if line]
    cs_per_min = p.cs / max(match.duration / 60, 1)
    details = (f"{cs_per_min:.1f} CS/min", t(lang, "damage", damage=f"{p.damage:,}"), f"{p.vision} vision")
    lines.append("-# " + " · ".join(details))
    embed = discord.Embed(color=color, description="\n".join(lines))
    version = await utils.get_ddragon_version()
    embed.set_thumbnail(url=DDRAGON_CHAMPION_ICON.format(version=version, champion=p.champion))
    embed.set_footer(
        text=f"{utils.queue_name(match.queue_id, lang)} · {utils.format_duration(match.duration)}"
    )

    file = None
    strip = await images.build_game_strip(p)
    if strip is not None:
        file = discord.File(strip, filename=image_name)
        embed.set_image(url=f"attachment://{image_name}")
    return embed, file
