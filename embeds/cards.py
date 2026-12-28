"""Carte d'une partie pour un joueur (alerte de fin de partie et historique)."""

from __future__ import annotations

import asyncio

import discord

from i18n import DEFAULT_LANGUAGE, has, t
from models import Match, Participant
from ranks import LpChange, short_label

from . import draw, images, utils
from .pictures import GamePicture, Stat, draw_game, score_color, signed_color
from .utils import COLOR_LOSS, COLOR_REMAKE, COLOR_WIN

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
    player: str = "",
    streak: int = 0,
    lp: LpChange | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[discord.Embed, list[discord.File]]:
    """`player` : pseudo, à donner si la phrase du message ne suffit pas à savoir de qui il s'agit."""
    p = participant
    if match.is_remake(p):
        color, tint, result = COLOR_REMAKE, draw.MUTED, "Remake"
    else:
        color, tint = (COLOR_WIN, draw.WIN) if p.win else (COLOR_LOSS, draw.LOSS)
        result = t(lang, "victory" if p.win else "defeat")
        if match.is_arena and has(f"arena_place_{p.placement}"):
            # Arène : la place compte plus que « victoire » (top 4) ou « défaite ».
            result = t(lang, f"arena_place_{p.placement}")

    champion = await utils.champion_name(p.champion)
    score = match.score(p)
    streak_label = streak_text(streak, lang)
    cs_per_min = f"{p.cs / max(match.duration / 60, 1):.1f}"
    context = f"{utils.queue_name(match.queue_id, lang)} · {utils.format_duration(match.duration)}"

    # Version texte, envoyée si l'image ne peut pas être dessinée.
    note = f" · {format_score(score, lang)}" if score is not None else ""
    lines = [f"### {champion} · {result}", f"**{p.kills} / {p.deaths} / {p.assists}**{note}"]
    lines += [line for line in (lp.line(lang) if lp else "", streak_label) if line]
    details = (f"{cs_per_min} CS/min", t(lang, "damage", damage=f"{p.damage:,}"), f"{p.vision} vision")
    lines.append("-# " + " · ".join(details))
    embed = discord.Embed(color=color, description="\n".join(lines), title=player or None)
    embed.set_footer(text=context)

    stats = [Stat(t(lang, "champ_stat_kda"), f"{p.kills} / {p.deaths} / {p.assists}")]
    if score is not None:
        value = format_score(score, lang).removesuffix("/10")
        stats.append(Stat(t(lang, "compare_score"), value, score_color(score)))
    if lp and lp.delta is not None:
        stats.append(Stat("LP", utils.signed_lp(lp.delta).removesuffix(" LP"), signed_color(lp.delta)))
    stats += [
        Stat("CS/min", cs_per_min),
        Stat(t(lang, "champ_stat_damage"), f"{p.damage:,}"),
        Stat(t(lang, "compare_vision"), str(p.vision)),
    ]
    art, (spells, items, position) = await asyncio.gather(
        images.champion_art(p.champion), images.game_icons(p)
    )
    ranked = lp.new if lp and lp.new.lp is not None else None
    picture = GamePicture(
        player=player,
        champion=champion,
        result=result,
        color=tint,
        context=context,
        stats=stats,
        streak=streak_label,
        streak_color=signed_color(streak),
        art=art,
        spells=spells,
        items=items,
        position=position,
        emblem=images.rank_emblem(ranked.tier) if ranked else None,
        rank=short_label(ranked, lang) if ranked else "",
        lp=f"{ranked.lp} LP" if ranked else "",
    )
    return await draw.illustrate(embed, image_name, lambda: draw_game(picture))
