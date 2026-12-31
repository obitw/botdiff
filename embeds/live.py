"""Alerte « en game » : un joueur suivi vient de lancer une partie."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

import discord

from database import TrackedPlayer
from i18n import DEFAULT_LANGUAGE, t, variant_key
from leaderboard import COUNTED_QUEUES
from models import MODE_ARENA, LiveGame
from ranks import Rank, short_label

from . import draw, images, utils
from .cards import streak_text
from .pictures import LivePlayer, draw_live, signed_color
from .utils import COLOR_INFO, TEAM_CONFIG


def _queue_rank(player: TrackedPlayer, game: LiveGame) -> Rank | None:
    """Rang du joueur dans la file de la partie (Solo/Duo ou Flex)."""
    if game.is_ranked_solo:
        tier, division, lp = player.solo_tier, player.solo_rank, player.solo_lp
    else:
        tier, division, lp = player.flex_tier, player.flex_rank, player.flex_lp
    return Rank(tier, division, lp) if tier and division else None


def _opposed(game: LiveGame, players: list[TrackedPlayer]) -> bool:
    parts = (game.participant(p.puuid) for p in players)
    return len({part.team_id for part in parts if part is not None}) > 1


def live_key(game: LiveGame, players: list[TrackedPlayer], moments: Iterable[str]) -> str:
    """Clé de la phrase au-dessus de l'alerte. `moments` : ce qui est vrai de tous (« again »…)."""
    # En Arène, Riot ne donne pas les équipes de deux.
    if game.mode != MODE_ARENA and _opposed(game, players):
        return "game_started_versus"
    mode = game.mode
    if game.is_ranked and not any(_queue_rank(p, game) for p in players):
        mode = None  # placements : pas encore de LP
    return variant_key("game_started_many" if len(players) > 1 else "game_started", mode, *moments)


async def build_live_card(
    game: LiveGame, players: list[TrackedPlayer], lang: str = DEFAULT_LANGUAGE
) -> tuple[discord.Embed, list[discord.File]]:
    """Champion, rang de la file (en classée) et série en cours de chaque joueur suivi dans la partie.

    Ni titre ni emoji : la phrase au-dessus dit déjà qui lance une partie.
    """
    champions = await utils.get_champions()
    present = [(pl, part) for pl in players if (part := game.participant(pl.puuid)) is not None]
    present.sort(key=lambda item: item[1].team_id)
    found = [champions.get(part.champion_id) for _, part in present]
    arts = await asyncio.gather(*(images.champion_art(c.key if c else None) for c in found))

    alone = len(present) == 1
    opposed = _opposed(game, players)
    lines, rows = [], []
    for (player, part), champion, art in zip(present, found, arts, strict=True):
        name = champion.name if champion else f"#{part.champion_id}"
        rank = _queue_rank(player, game) if game.is_ranked else None
        rank_label = short_label(rank, lang) if rank else t(lang, "live_unranked") if game.is_ranked else ""
        # Série : seulement dans les files qui la comptent (ni ARAM, ni Arène).
        streak = streak_text(player.streak, lang) if game.queue_id in COUNTED_QUEUES else None
        if alone:
            who = f"**{name}**"  # le pseudo est dans la phrase
        else:
            icon = f"{TEAM_CONFIG.get(part.team_id, TEAM_CONFIG[0])['icon']} " if opposed else ""
            who = f"{icon}**{player.ref.display}** · {name}"
        lines.append(" · ".join(text for text in (who, rank_label, streak) if text))
        rows.append(
            LivePlayer(
                name="" if alone else player.riot_id,
                champion=name,
                art=art,
                emblem=images.rank_emblem(rank.tier) if rank else None,
                rank=rank_label,
                streak=streak,
                streak_color=signed_color(player.streak),
                side=(draw.BLUE if part.team_id == 100 else draw.RED) if opposed else None,
            )
        )
    if opposed:
        lines.append(f"-# {t(lang, 'live_opposite_teams')}")

    queue = utils.queue_name(game.queue_id, lang)
    embed = discord.Embed(description="\n".join(lines), color=COLOR_INFO)
    embed.set_footer(text=queue)
    card, files = await draw.illustrate(embed, "live", lambda: draw_live(rows, queue))
    if not alone:  # seul, la file est écrite dans l'image
        card.set_footer(text=f"{queue} · {t(lang, 'live_opposite_teams')}" if opposed else queue)
    return card, files
