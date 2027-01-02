"""Panneau du serveur : qui est en game, et classement par rang Solo/Duo (voir panel.py)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import discord

from database import TrackedPlayer
from emojis import Emojis, tier_emoji
from i18n import DEFAULT_LANGUAGE, t
from models import LiveGame, match_sort_key
from ranks import Rank, rank_value, short_label

from . import utils
from .utils import COLOR_INFO, COLOR_NEUTRAL, COLOR_WIN, signed_lp

# Discord : 4096 caractères au plus par embed, 6000 en tout (une icône en prend une trentaine).
MAX_LIVE = 16
MAX_RANKED = 25
MEDALS = ("🥇", "🥈", "🥉")


@dataclass(frozen=True)
class Playing:
    player: TrackedPlayer
    game: LiveGame
    champion: utils.Champion | None
    champion_id: int


def _solo_rank(player: TrackedPlayer) -> Rank | None:
    if not (player.solo_tier and player.solo_rank):
        return None
    return Rank(player.solo_tier, player.solo_rank, player.solo_lp)


def _rank_order(player: TrackedPlayer) -> tuple[int, int, int, str]:
    """Du meilleur rang au moins bon, puis les non classés."""
    name = player.ref.display.lower()
    rank = _solo_rank(player)
    if rank is None:
        return (1, 0, 0, name)
    total = Rank(rank.tier, rank.division, rank.lp or 0).total_lp or 0
    return (0, -total, -rank_value(rank.tier, rank.division), name)


def _in_game(player: TrackedPlayer, game: LiveGame | None) -> bool:
    """Spectator garde parfois quelques instants une partie dont on a déjà le résultat."""
    return (
        game is not None
        and game.worth_an_alert
        and game.participant(player.puuid) is not None
        and (player.last_match_id is None or match_sort_key(player.last_match_id) != game.game_id)
    )


async def _playing(players: list[TrackedPlayer], games: Mapping[str, LiveGame]) -> list[Playing]:
    """Les joueurs d'une même partie ensemble, la plus ancienne d'abord."""
    found = [(p, games[p.puuid]) for p in players if _in_game(p, games.get(p.puuid))]
    found.sort(key=lambda item: (item[1].started_at or float("inf"), item[1].game_id))
    champions = await utils.get_champions() if found else {}
    result = []
    for player, game in found:
        part = game.participant(player.puuid)
        assert part is not None
        result.append(Playing(player, game, champions.get(part.champion_id), part.champion_id))
    return result


def _live_line(playing: Playing, icons: Mapping[str, str], lang: str) -> str:
    champion, game = playing.champion, playing.game
    icon = icons.get(champion.key, "") if champion else ""
    name = champion.name if champion else f"#{playing.champion_id}"
    # Date relative : Discord fait avancer la durée tout seul entre deux cycles.
    since = f"<t:{game.started_at}:R>" if game.started_at else t(lang, "panel_loading")
    queue = utils.queue_name(game.queue_id, lang)
    return f"{icon} **{playing.player.riot_id}** · {name} · {queue} · {since}".strip()


def _ranking_line(
    place: int, player: TrackedPlayer, lp: int | None, icons: Mapping[str, str], lang: str
) -> str:
    rank = _solo_rank(player)
    if rank is None:
        return f"{place}\\. **{player.riot_id}** · {t(lang, 'live_unranked')}"
    # « \\. » : sinon Discord en fait une liste, avec ses propres numéros et un retrait.
    number = MEDALS[place - 1] if place <= len(MEDALS) else f"{place}\\."
    icon = icons.get(tier_emoji(rank.tier), "")
    parts = [f"**{player.riot_id}**", short_label(rank, lang)]
    if rank.lp is not None:
        parts.append(f"{rank.lp} LP")
    if lp is not None:
        trend = "📈 " if lp > 0 else "📉 " if lp < 0 else ""
        parts.append(trend + t(lang, "panel_today", lp=signed_lp(lp)))
    return " ".join(text for text in (number, icon, " · ".join(parts)) if text)


def _more(count: int, lang: str) -> list[str]:
    return [f"-# {t(lang, 'panel_more', count=count)}"] if count > 0 else []


async def build_panel_embeds(
    players: list[TrackedPlayer],
    games: Mapping[str, LiveGame],
    day_lp: Mapping[str, int],
    now: float,
    emojis: Emojis,
    lang: str = DEFAULT_LANGUAGE,
    incomplete: bool = False,
) -> list[discord.Embed]:
    """`games` et `day_lp` par PUUID. `incomplete` : on ne sait pas pour tout le monde qui est en game."""
    playing = await _playing(players, games)
    ranking = sorted(players, key=_rank_order)
    shown, ranked = playing[:MAX_LIVE], ranking[:MAX_RANKED]
    icons = await emojis.load(
        [p.champion.key for p in shown if p.champion],
        [rank.tier for p in ranked if (rank := _solo_rank(p))],
    )

    live = [_live_line(p, icons, lang) for p in shown] + _more(len(playing) - MAX_LIVE, lang)
    if incomplete:
        live.append(f"-# {t(lang, 'panel_incomplete')}")
    elif not live:
        live.append(t(lang, "panel_nobody"))

    lines = [_ranking_line(i, p, day_lp.get(p.puuid), icons, lang) for i, p in enumerate(ranked, start=1)]
    lines += _more(len(ranking) - MAX_RANKED, lang)
    if not lines:
        lines.append(t(lang, "panel_no_players"))
    lines.append(f"-# {t(lang, 'panel_updated', when=f'<t:{int(now)}:R>')}")
    return [
        discord.Embed(
            title=t(lang, "panel_live_title"),
            description="\n".join(live),
            color=COLOR_WIN if playing else COLOR_NEUTRAL,
        ),
        discord.Embed(title=t(lang, "panel_ranking_title"), description="\n".join(lines), color=COLOR_INFO),
    ]
