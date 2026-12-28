"""Bilan LP du jour : LP gagnés ou perdus en Solo/Duo par chaque joueur suivi, de minuit à minuit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from database import PlayedGame
from leaderboard import TIMEZONE
from models import QUEUE_RANKED_SOLO, PlayerRef


@dataclass(frozen=True)
class DayLp:
    ref: PlayerRef
    lp: int
    wins: int
    losses: int


def day_bounds(day: date) -> tuple[int, int]:
    """0 h et 0 h le lendemain (exclu), en secondes Unix."""
    start, end = (datetime.combine(d, time(0), TIMEZONE) for d in (day, day + timedelta(days=1)))
    return int(start.timestamp()), int(end.timestamp())


def compute_day(games: list[PlayedGame]) -> list[DayLp]:
    """Du plus gros gain à la plus grosse perte. Un joueur aux LP inconnus (placements) est omis."""
    by_player: dict[str, list[PlayedGame]] = {}
    for game in games:
        if game.queue_id == QUEUE_RANKED_SOLO:
            by_player.setdefault(game.puuid, []).append(game)
    days = []
    for played in by_player.values():
        deltas = [g.lp_delta for g in played if g.lp_delta is not None]
        if deltas:
            wins = sum(g.win for g in played)
            days.append(DayLp(played[-1].ref, sum(deltas), wins, len(played) - wins))
    return sorted(days, key=lambda d: (-d.lp, d.ref.display.lower()))
