"""Alerte « en game » : un joueur suivi vient de lancer une partie."""

from __future__ import annotations

from datetime import UTC, datetime

import discord

from database import TrackedPlayer
from i18n import DEFAULT_LANGUAGE, t
from leaderboard import COUNTED_QUEUES
from models import LiveGame
from ranks import Rank

from . import utils
from .cards import streak_text
from .utils import COLOR_INFO, DDRAGON_CHAMPION_ICON, TEAM_CONFIG


def _player_line(player: TrackedPlayer, champion: str, team_id: int, game: LiveGame, lang: str) -> str:
    """Pseudo et champion ; rang de la file en classée (Solo/Duo ou Flex), série dans les files
    qui la comptent."""
    icon = TEAM_CONFIG.get(team_id, TEAM_CONFIG[0])["icon"]
    parts = [f"{icon} **{player.ref.display}** — {champion}"]
    if game.is_ranked:
        if game.is_ranked_solo:
            tier, division, lp = player.solo_tier, player.solo_rank, player.solo_lp
        else:
            tier, division, lp = player.flex_tier, player.flex_rank, player.flex_lp
        parts.append(Rank(tier, division, lp).label if tier and division else t(lang, "live_unranked"))
    if game.queue_id in COUNTED_QUEUES and (streak := streak_text(player.streak, lang)):
        parts.append(streak)
    return "  •  ".join(parts)


async def build_live_embed(
    game: LiveGame, players: list[TrackedPlayer], lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """Une ligne par joueur suivi dans la partie : champion, rang de la file (en classée), série en cours."""
    champions = await utils.get_champions()
    present = [(pl, part) for pl in players if (part := game.participant(pl.puuid)) is not None]
    present.sort(key=lambda item: item[1].team_id)

    lines, first_key = [], None
    for player, part in present:
        champion = champions.get(part.champion_id)
        first_key = first_key or (champion.key if champion else None)
        name = champion.name if champion else f"#{part.champion_id}"
        lines.append(_player_line(player, name, part.team_id, game, lang))
    if len({part.team_id for _, part in present}) > 1:
        lines += ["", t(lang, "live_opposite_teams")]

    embed = discord.Embed(title=t(lang, "live_title"), description="\n".join(lines), color=COLOR_INFO)
    if first_key:
        version = await utils.get_ddragon_version()
        embed.set_thumbnail(url=DDRAGON_CHAMPION_ICON.format(version=version, champion=first_key))
    embed.set_footer(text=utils.queue_name(game.queue_id, lang))
    if game.started_at:
        embed.timestamp = datetime.fromtimestamp(game.started_at, UTC)
    return embed
