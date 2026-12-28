"""Historique des dernières parties d'un joueur (format compact : une ligne par partie)."""

from __future__ import annotations

from pathlib import Path

import discord

from i18n import DEFAULT_LANGUAGE
from models import Match, Participant, PlayerRef

from .cards import format_score
from .utils import COLOR_INFO, dpm_url, format_duration, queue_name

BANNER_PATH = Path(__file__).parent.parent / "assets" / "history_banner.png"


def _game_line(match: Match, p: Participant, lang: str) -> str:
    if match.is_remake(p):
        emoji = "🏳️"
    elif p.win:
        emoji = "🏆"
    else:
        emoji = "💀"
    score = match.score(p)
    note = f" · 📝 {format_score(score, lang)}" if score is not None else ""
    cs_per_min = p.cs / max(match.duration / 60, 1)
    return (
        f"{emoji} **{p.champion}** · {p.kills}/{p.deaths}/{p.assists} ({p.kda:.2f})"
        f" · {p.cs} CS ({cs_per_min:.1f}/min)\n"
        f"-# {queue_name(match.queue_id, lang)} · {format_duration(match.duration)}{note}"
    )


async def build_history_embed(
    player: PlayerRef, matches: list[Match], lang: str = DEFAULT_LANGUAGE
) -> tuple[list[discord.Embed], list[discord.File], discord.ui.View]:
    lines = [_game_line(m, part, lang) for m in matches if (part := m.participant(player.puuid)) is not None]
    embed = discord.Embed(title=f"📜  {player.display}", description="\n".join(lines), color=COLOR_INFO)

    files: list[discord.File] = []
    if BANNER_PATH.exists():
        files.append(discord.File(str(BANNER_PATH), filename="history_banner.png"))
        embed.set_thumbnail(url="attachment://history_banner.png")

    view = discord.ui.View()
    view.add_item(
        discord.ui.Button(
            label=f"DPM.LOL — {player.riot_id}",
            url=dpm_url(player.riot_id, player.tag),
            style=discord.ButtonStyle.link,
        )
    )
    return [embed], files, view
