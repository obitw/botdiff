"""Note d'un joueur sur la Faille, avec les mêmes catégories que le DPM Score de dpm.lol.

DPM ne publie que les points obtenus, pas ses formules : les points fixes (kills, morts, objectifs…) sont les
siens, les autres sont réglés sur 16 de ses notes (ADC et jungle, parties de 17 à 41 minutes), à 3 points
près en moyenne. La jungle a son propre barème, comme chez DPM. Tout est compté sur 100, puis ramené sur 10.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from models import Match, Participant

BASE, WIN = 31, 12  # un joueur moyen arrive autour de 50
DEATHLESS = 4  # aucune mort


class Usual(NamedTuple):
    """Valeurs habituelles à un poste, par minute, dans une partie de 33 minutes ; `cs_10` : sbires à 10 minutes. 0 : non compté."""

    cs: float
    gold: float
    damage: float
    vision: float
    cs_10: float


USUAL = {
    "TOP": Usual(6.5, 400, 700, 0.65, 58),
    "MIDDLE": Usual(6.5, 400, 750, 0.7, 58),
    "BOTTOM": Usual(6.7, 420, 750, 0.65, 58),
    "UTILITY": Usual(0, 290, 400, 1.9, 0),
}
# Plus une partie dure, plus on fait de dégâts et de vision par minute : sans en tenir compte, une partie vite
# gagnée serait mal notée. Mesuré sur 78 parties : part en plus par minute, et dégâts d'un jungler.
USUAL_MINUTES, GROWTH = 33, 0.015
# Points de l'équipe pour chaque objectif (noms de l'API Riot ; horde : larves du Néant).
OBJECTIVES = {"riftHerald": 3, "dragon": 2, "baron": 2, "horde": 0.5}
OBJECTIVES_MAX = 14


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def is_rated(match: Match) -> bool:
    """Deux équipes avec les cinq postes : sans adversaire direct (ARAM, joueur sans poste), pas de comparaison."""
    positions = sorted((*USUAL, "JUNGLE"))
    teams: dict[int, list[str]] = {}
    for p in match.participants:
        teams.setdefault(p.team_id, []).append(p.position)
    return len(teams) == 2 and all(sorted(team) == positions for team in teams.values())


def rift_score(match: Match, p: Participant) -> float:
    """Note sur 10. `match` doit être notée ainsi (is_rated)."""
    opponent = next(x for x in match.participants if x.team_id != p.team_id and x.position == p.position)
    team = [x for x in match.participants if x.team_id == p.team_id]
    if p.position == "JUNGLE":
        points = _jungle(match, p, opponent, team)
    else:
        points = (
            BASE
            + WIN * p.win
            + _kda(p)
            + _rates(p, match.duration / 60)
            + _versus(p, opponent)
            + _objectives(match, p)
            + _team(p, team)
            + _lane(p)
        )
    return round(_clamp(points, 0, 100) / 10, 1)


def _kda(p: Participant) -> float:
    return 0.75 * (p.kills + p.assists) - 1.5 * p.deaths + DEATHLESS * (p.deaths == 0)


def _rates(p: Participant, minutes: float) -> float:
    """CS, or, dégâts et vision par minute."""
    usual = USUAL[p.position]
    growth = 1 + GROWTH * (minutes - USUAL_MINUTES)
    points = 0.0
    if usual.cs:
        points += _clamp((p.cs / minutes / usual.cs - 1) * 5, -2.5, 2.5)
    points += _clamp((p.gold / minutes / usual.gold - 1) * 12, -3.6, 3.6)
    points += _clamp((p.damage / minutes / (usual.damage * growth) - 1) * 9, -3.6, 3.6)
    return points + _clamp((p.vision / minutes / (usual.vision * growth) - 1) * 3, -2, 2)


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


# ── Jungle ──────────────────────────────────────────────────
JUNGLE_BASE, JUNGLE_WIN = 6.4, 14.5
JUNGLE_CS_10 = 65  # CS de jungle à 10 minutes, si Riot ne les donne pas


def _jungle_rates(p: Participant, minutes: float) -> float:
    points = _clamp((p.cs / minutes - 5) * 1.64, -7, 7)
    points += _clamp((p.gold / minutes - 235) * 0.039, -12, 12)
    usual_damage = max(330 + 30 * (minutes - 20), 200)
    points += _clamp((p.damage / minutes / usual_damage - 1) * 7.8, -7, 6)
    return points + min(p.vision / minutes * 3.07, 2.5)


def _jungle(match: Match, p: Participant, opponent: Participant, team: list[Participant]) -> float:
    points = JUNGLE_BASE + JUNGLE_WIN * p.win + _kda(p) + _jungle_rates(p, match.duration / 60)
    points += _clamp(1.2 * (p.xp - opponent.xp) / 1000, -4, 4)
    points += _clamp(1.5 * (p.gold - opponent.gold) / 1000, -4, 4)
    points += _clamp(2.7 * (p.vision / max(opponent.vision, 1) - 1), -2, 4)

    taken = match.objectives.get(p.team_id, {})
    points += 3 * taken.get("riftHerald", 0) + min(4 * taken.get("dragon", 0), 8)
    points += 2 * taken.get("baron", 0) + 0.5 * taken.get("horde", 0) + p.objective_damage / 20000

    points += 2.5 * (p.kills + p.assists) / max(sum(x.kills for x in team), 1)
    points += 5 * p.damage / max(sum(x.damage for x in team), 1)
    points += 5 * p.damage_taken / max(sum(x.damage_taken for x in team), 1)

    points += _clamp(((p.jungle_10 or JUNGLE_CS_10) - 26.8) * 0.207, 0, 12)
    return points + 1.5 * p.first_crabs + 0.5 * p.crabs + min(0.44 * p.ally_kills, 5)
