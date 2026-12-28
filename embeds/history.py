"""Historique des dernières parties d'un joueur (format compact : une ligne par partie)."""

from __future__ import annotations

import discord

from i18n import DEFAULT_LANGUAGE, t
from models import Match, Participant, PlayerRef

from . import draw, images
from .cards import format_score
from .pictures import HistoryRow, draw_history, score_color
from .utils import COLOR_INFO, champion_name, dpm_url, format_duration, queue_name


def _game_line(match: Match, p: Participant, lang: str) -> str:
    if match.is_remake(p):
        emoji = "🏳️"
    elif p.win:
        emoji = "✅"
    else:
        emoji = "❌"
    score = match.score(p)
    note = f" · {format_score(score, lang)}" if score is not None else ""
    return (
        f"{emoji} **{p.champion}** · {p.kills}/{p.deaths}/{p.assists}{note}\n"
        f"-# {queue_name(match.queue_id, lang)} · {format_duration(match.duration)}"
    )


async def build_history_embed(
    player: PlayerRef, matches: list[Match], lang: str = DEFAULT_LANGUAGE
) -> tuple[list[discord.Embed], list[discord.File], discord.ui.View]:
    games = [(m, part) for m in matches if (part := m.participant(player.puuid)) is not None]
    embed = discord.Embed(
        title=player.display,
        description="\n".join(_game_line(m, p, lang) for m, p in games),
        color=COLOR_INFO,
    )
    icons = await images.champion_icons(p.champion for _, p in games)
    rows, wins, losses = [], 0, 0
    for m, p in games:
        remake = m.is_remake(p)
        wins += p.win and not remake
        losses += not p.win and not remake
        score = m.score(p)
        rows.append(
            HistoryRow(
                champion=await champion_name(p.champion),
                icon=icons[p.champion],
                context=f"{queue_name(m.queue_id, lang)} · {format_duration(m.duration)}",
                kda=f"{p.kills} / {p.deaths} / {p.assists}",
                score=format_score(score, lang).removesuffix("/10") if score is not None else "",
                score_color=score_color(score or 0),
                color=draw.MUTED if remake else draw.WIN if p.win else draw.LOSS,
            )
        )
    record = t(lang, "record", wins=wins, losses=losses)
    card, files = await draw.illustrate(embed, "history", lambda: draw_history(player.riot_id, record, rows))

    view = discord.ui.View()
    view.add_item(
        discord.ui.Button(
            label="DPM.LOL",
            url=dpm_url(player.riot_id, player.tag),
            style=discord.ButtonStyle.link,
        )
    )
    return [card], files, view
