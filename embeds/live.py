"""Alerte « en game » : un joueur suivi vient de lancer une partie."""

from __future__ import annotations

import discord

from database import TrackedPlayer
from i18n import DEFAULT_LANGUAGE, t
from leaderboard import COUNTED_QUEUES
from models import LiveGame
from ranks import Rank

from . import utils
from .cards import streak_text
from .utils import COLOR_INFO, DDRAGON_CHAMPION_ICON, TEAM_CONFIG


def _player_details(player: TrackedPlayer, game: LiveGame, lang: str) -> list[str]:
    """Rang de la file en classée (Solo/Duo ou Flex), série dans les files qui la comptent."""
    parts = []
    if game.is_ranked:
        if game.is_ranked_solo:
            tier, division, lp = player.solo_tier, player.solo_rank, player.solo_lp
        else:
            tier, division, lp = player.flex_tier, player.flex_rank, player.flex_lp
        parts.append(Rank(tier, division, lp).label if tier and division else t(lang, "live_unranked"))
    if game.queue_id in COUNTED_QUEUES and (streak := streak_text(player.streak, lang)):
        parts.append(streak)
    return parts


async def build_live_embed(
    game: LiveGame, players: list[TrackedPlayer], lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """Champion, rang de la file (en classée) et série en cours de chaque joueur suivi dans la partie.

    Ni titre ni emoji : la phrase au-dessus dit déjà qui lance une partie.
    """
    champions = await utils.get_champions()
    present = [(pl, part) for pl in players if (part := game.participant(pl.puuid)) is not None]
    present.sort(key=lambda item: item[1].team_id)

    opposed = len({part.team_id for _, part in present}) > 1
    lines, first_key = [], None
    for player, part in present:
        champion = champions.get(part.champion_id)
        first_key = first_key or (champion.key if champion else None)
        name = champion.name if champion else f"#{part.champion_id}"
        if len(present) == 1:
            who = f"**{name}**"  # le pseudo est dans la phrase
        else:
            icon = f"{TEAM_CONFIG.get(part.team_id, TEAM_CONFIG[0])['icon']} " if opposed else ""
            who = f"{icon}**{player.ref.display}** · {name}"
        lines.append(" · ".join([who, *_player_details(player, game, lang)]))
    if opposed:
        lines.append(f"-# {t(lang, 'live_opposite_teams')}")

    embed = discord.Embed(description="\n".join(lines), color=COLOR_INFO)
    if first_key:
        version = await utils.get_ddragon_version()
        embed.set_thumbnail(url=DDRAGON_CHAMPION_ICON.format(version=version, champion=first_key))
    embed.set_footer(text=utils.queue_name(game.queue_id, lang))
    return embed
