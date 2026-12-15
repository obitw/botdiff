"""Évolution des LP d'un compte (courbe de /profile) : points enregistrés après chaque classée, variations et pic.

Riot ne donne que le rang actuel, jamais le passé : la courbe commence quand le bot suit le joueur.
"""

from __future__ import annotations

from dataclasses import dataclass

DAY = 24 * 3600
PERIODS = (30, 7)  # jours


@dataclass(frozen=True)
class LpPoint:
    at: int  # secondes Unix
    total: int  # LP cumulés depuis Iron IV (Rank.total_lp)


@dataclass(frozen=True)
class LpHistory:
    """Courbe d'une file classée : au moins deux points, dans l'ordre."""

    queue_id: int
    points: list[LpPoint]
    now: int


@dataclass(frozen=True)
class LpChange:
    days: int | None  # None : depuis le premier point
    delta: int


def with_current(points: list[LpPoint], total: int | None, now: int) -> list[LpPoint]:
    """Ajoute le rang actuel s'il a bougé depuis le dernier point (decay, partie pas encore vue)."""
    if total is None or (points and points[-1].total == total):
        return points
    return [*points, LpPoint(now, total)]


def changes(points: list[LpPoint], now: int) -> list[LpChange]:
    """Variation sur 30 et 7 jours. Si l'historique est plus court que 30 jours : depuis le début."""
    last = points[-1].total
    result = []
    for days in PERIODS:
        before = [p for p in points if p.at <= now - days * DAY]
        if before:
            result.append(LpChange(days, last - before[-1].total))
        elif not result:
            result.append(LpChange(None, last - points[0].total))
    return result


def peak(points: list[LpPoint]) -> LpPoint:
    """Point le plus haut (le plus ancien en cas d'égalité)."""
    return max(points, key=lambda p: p.total)
