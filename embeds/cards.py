"""Carte d'une partie pour un joueur (alerte de fin de partie et historique)."""

from __future__ import annotations

import discord

from i18n import DEFAULT_LANGUAGE, has, t
from models import Match, Participant

from . import images, utils
from .utils import CD_POSITION_ICON, COLOR_LOSS, COLOR_REMAKE, COLOR_WIN, DDRAGON_CHAMPION_ICON

STREAK_DISPLAY_MIN = 3
ARENA_PLACE_EMOJIS = {1: "🥇", 2: "🥈", 3: "🥉"}


def streak_text(streak: int, lang: str = DEFAULT_LANGUAGE) -> str | None:
    """« 🔥 4 victoires d'affilée », à partir de 3 parties ; None en dessous."""
    if streak >= STREAK_DISPLAY_MIN:
        return t(lang, "win_streak", count=streak)
    if streak <= -STREAK_DISPLAY_MIN:
        return t(lang, "lose_streak", count=-streak)
    return None


async def build_game_card(
    match: Match,
    participant: Participant,
    image_name: str,
    *,
    show_damage: bool = True,
    streak: int = 0,
    lp_line: str = "",
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[discord.Embed, discord.File | None]:
    p = participant
    if match.is_remake(p):
        color, result, emoji = COLOR_REMAKE, "Remake", "🏳️"
    elif match.is_arena and has(f"arena_place_{p.placement}"):
        # Arène : la place compte plus que « victoire » (top 4) ou « défaite ».
        color = COLOR_WIN if p.win else COLOR_LOSS
        result = t(lang, f"arena_place_{p.placement}")
        emoji = ARENA_PLACE_EMOJIS.get(p.placement, "🏅" if p.win else "💀")
    elif p.win:
        color, result, emoji = COLOR_WIN, t(lang, "victory"), "🏆"
    else:
        color, result, emoji = COLOR_LOSS, t(lang, "defeat"), "💀"

    cs_per_min = p.cs / max(match.duration / 60, 1)
    stats = [f"CS {p.cs} ({cs_per_min:.1f}/min)"]
    if show_damage:
        stats.append(t(lang, "damage", damage=f"{p.damage:,}"))
    stats.append(f"👁 {p.vision}")

    lines = [f"### {emoji} {p.champion} — {result}"]
    if lp_line:
        lines.append(lp_line.rstrip("\n"))
    if streak_line := streak_text(streak, lang):
        lines.append(streak_line)
    lines += [f"**{p.kills} / {p.deaths} / {p.assists}**  ({p.kda:.2f} KDA)", "  •  ".join(stats)]
    embed = discord.Embed(color=color, description="\n".join(lines))
    if has(f"lane_{p.position}"):  # poste joué ; inconnu hors Faille (ARAM, Arène)
        lane = t(lang, f"lane_{p.position}")
        embed.set_author(
            name=lane[0].upper() + lane[1:], icon_url=CD_POSITION_ICON.format(position=p.position.lower())
        )
    version = await utils.get_ddragon_version()
    embed.set_thumbnail(url=DDRAGON_CHAMPION_ICON.format(version=version, champion=p.champion))
    embed.set_footer(
        text=f"{utils.queue_name(match.queue_id, lang)}  •  {utils.format_duration(match.duration)}"
    )

    file = None
    strip = await images.build_game_strip(p)
    if strip is not None:
        file = discord.File(strip, filename=image_name)
        embed.set_image(url=f"attachment://{image_name}")
    return embed, file
