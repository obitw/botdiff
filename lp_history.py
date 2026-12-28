"""Évolution des LP d'un compte (courbe de /profile) : points enregistrés après chaque classée, variations et pic.

Riot ne donne que le rang actuel, jamais le passé. Avant le début du suivi, la courbe est estimée en remontant
les dernières classées depuis le rang connu.
"""

from __future__ import annotations

from dataclasses import dataclass

DAY = 24 * 3600
PERIODS = (30, 7)  # jours
ESTIMATED_GAMES = 30  # classées de la courbe, tant que le bot n'en a pas enregistré autant
LP_PER_GAME = 20  # gain ou perte estimé d'une partie
PLACEMENT_GAMES = 5  # pas de rang avant, donc pas de LP à remonter


@dataclass(frozen=True)
class LpPoint:
    at: int  # secondes Unix
    total: int  # LP cumulés depuis Iron IV (Rank.total_lp)
    estimated: bool = False


@dataclass(frozen=True)
class LpHistory:
    """Courbe Solo/Duo : au moins deux points, dans l'ordre."""

    points: list[LpPoint]
    now: int

    @property
    def recorded(self) -> list[LpPoint]:
        """Points réels, pour les chiffres : l'estimation dérive vite (défaites à 0 LP…), elle ne sert qu'au tracé."""
        return [p for p in self.points if not p.estimated]


@dataclass(frozen=True)
class LpChange:
    days: int | None  # None : depuis le premier point
    delta: int


def missing_games(points: list[LpPoint], season_games: int) -> int:
    """Nombre de dernières classées à parcourir pour compléter la courbe, 0 si elle est assez longue.

    `season_games` : classées de la saison. Au-delà, le rang a été remis à zéro.
    """
    if not points or len(points) > ESTIMATED_GAMES:
        return 0
    return max(min(ESTIMATED_GAMES, season_games - PLACEMENT_GAMES), 0)


def with_estimate(points: list[LpPoint], games: list[tuple[int, bool]]) -> list[LpPoint]:
    """Ajoute avant `points` les LP estimés. `games` : (fin de partie, victoire), de la plus récente à la plus
    ancienne."""
    total, past = points[0].total, []
    before = [game for game in games if game[0] <= points[0].at]
    for i, (_, win) in enumerate(before):
        total = max(total - (LP_PER_GAME if win else -LP_PER_GAME), 0)
        # LP d'avant cette partie : ceux de la fin de la précédente.
        at = before[i + 1][0] if i + 1 < len(before) else before[i][0] - 1800
        past.append(LpPoint(at, total, estimated=True))
    return [*reversed(past), *points]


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
