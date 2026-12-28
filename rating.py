"""Note d'un joueur sur la Faille, avec les mêmes catégories que le DPM Score de dpm.lol.

DPM ne publie que les points obtenus, pas ses formules : les points fixes (kills, morts, objectifs…) sont les
siens, les autres sont réglés sur 15 de ses notes (28 décembre 2026, ADC et jungle), à 3 points près en
moyenne. Tout est compté sur 100, puis ramené sur 10.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from models import Match, Participant

BASE, WIN = 31, 12  # un joueur moyen arrive autour de 50


class Usual(NamedTuple):
    """Valeurs habituelles à un poste, par minute ; `cs_10` : sbires à 10 minutes. 0 : non compté."""

    cs: float
    gold: float
    damage: float
    vision: float
    cs_10: float


USUAL = {
    "TOP": Usual(6.5, 400, 700, 0.65, 58),
    "JUNGLE": Usual(6, 410, 620, 0.8, 0),
    "MIDDLE": Usual(6.5, 400, 750, 0.7, 58),
    "BOTTOM": Usual(6.7, 420, 750, 0.65, 58),
    "UTILITY": Usual(0, 290, 400, 1.9, 0),
}
# Points de l'équipe pour chaque objectif (noms de l'API Riot ; horde : larves du Néant).
OBJECTIVES = {"riftHerald": 3, "dragon": 2, "baron": 2, "horde": 0.5}
OBJECTIVES_MAX = 14


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def is_rated(match: Match) -> bool:
    """Deux équipes avec les cinq postes : sans adversaire direct (ARAM, joueur sans poste), pas de comparaison."""
    teams: dict[int, list[str]] = {}
    for p in match.participants:
        teams.setdefault(p.team_id, []).append(p.position)
    return len(teams) == 2 and all(sorted(positions) == sorted(USUAL) for positions in teams.values())


def rift_score(match: Match, p: Participant) -> float:
    """Note sur 10. `match` doit être notée ainsi (is_rated)."""
    opponent = next(x for x in match.participants if x.team_id != p.team_id and x.position == p.position)
    team = [x for x in match.participants if x.team_id == p.team_id]
    points = (
        BASE
        + WIN * p.win
        + _global(p, match.duration / 60)
        + _versus(p, opponent)
        + _objectives(match, p)
        + _team(p, team)
        + _lane(p)
    )
    return round(_clamp(points, 0, 100) / 10, 1)


def _global(p: Participant, minutes: float) -> float:
    usual = USUAL[p.position]
    points = 0.75 * (p.kills + p.assists) - 1.5 * p.deaths
    if usual.cs:
        points += _clamp((p.cs / minutes / usual.cs - 1) * 5, -2.5, 2.5)
    points += _clamp((p.gold / minutes / usual.gold - 1) * 12, -3.6, 3.6)
    points += _clamp((p.damage / minutes / usual.damage - 1) * 9, -3.6, 3.6)
    return points + _clamp((p.vision / minutes / usual.vision - 1) * 3, -2, 2)


def _versus(p: Participant, opponent: Participant) -> float:
    """Face à l'adversaire du même poste."""
    points = sum(_clamp(0.6 * gap / 1000, -2.5, 2.5) for gap in (p.xp - opponent.xp, p.gold - opponent.gold))
    points += _clamp(0.6 * (p.vision / max(opponent.vision, 1) - 1), -0.6, 1.2)
    if USUAL[p.position].cs:
        points += _clamp(0.05 * p.cs_lead, 0, 2.5)
    return points


def _objectives(match: Match, p: Participant) -> float:
    taken = match.objectives.get(p.team_id, {})
    points = sum(value * taken.get(name, 0) for name, value in OBJECTIVES.items())
    return min(points, OBJECTIVES_MAX) + min(p.objective_damage / 8300, 5)


def _team(p: Participant, team: list[Participant]) -> float:
    points = 6.3 * (p.kills + p.assists) / max(sum(x.kills for x in team), 1)
    if p.position != "UTILITY":
        share = p.damage / max(sum(x.damage for x in team), 1)
        points += _clamp((share - 1 / len(team)) * 37, -4, 6)
    return points


def _lane(p: Participant) -> float:
    points = 1.5 * min(p.solo_kills, 4) + 0.75 * p.turrets + min(0.15 * p.plates, 2.5)
    if (usual := USUAL[p.position].cs_10) and p.cs_10:
        points += _clamp((p.cs_10 - usual) * 0.12, -3, 3)
    return points
