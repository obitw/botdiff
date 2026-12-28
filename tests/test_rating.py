"""Note sur la Faille (rating.py)."""

from __future__ import annotations

from dataclasses import replace

import pytest

import rating
from models import Match

from .conftest import make_match, make_participant

POSITIONS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
# Une vraie partie : kills, morts, assists, dégâts, or, XP, vision, CS.
LOSERS = (
    (3, 5, 10, 46444, 12832, 22321, 35, 200),
    (7, 6, 13, 22647, 15251, 19259, 21, 227),
    (4, 6, 10, 28052, 15157, 18764, 32, 275),
    (17, 12, 6, 49623, 18626, 15998, 26, 199),
    (3, 13, 12, 27279, 10515, 13037, 64, 71),
)
WINNERS = (
    (5, 4, 4, 22163, 15943, 23792, 17, 294),
    (9, 4, 10, 21654, 18695, 23948, 35, 290),
    (12, 9, 8, 26988, 15714, 20312, 30, 224),
    (10, 7, 12, 36536, 18673, 19377, 38, 245),
    (6, 10, 14, 26495, 13188, 16530, 92, 60),
)


def _match(**kwargs) -> Match:
    """Joueurs l0 à l4 (perdants) et w0 à w4 (gagnants), dans l'ordre des postes."""
    parts = []
    for prefix, team, players in (("l", 100, LOSERS), ("w", 200, WINNERS)):
        for i, (k, d, a, damage, gold, xp, vision, cs) in enumerate(players):
            part = make_participant(f"{prefix}{i}", team, team == 200, "Ahri", k, d, a, damage)
            part |= {"goldEarned": gold, "champExperience": xp, "visionScore": vision}
            part |= {"totalMinionsKilled": cs, "neutralMinionsKilled": 0, "teamPosition": POSITIONS[i]}
            parts.append(part)
    parts[8] |= {
        "damageDealtToObjectives": 23325,
        "turretTakedowns": 3,
        "challenges": {
            "soloKills": 2,
            "turretPlatesTaken": 16,
            "laneMinionsFirst10Minutes": 47,
            "maxCsAdvantageOnLaneOpponent": 45,
        },
    }
    data = make_match("EUW1_1", parts, duration=2245, **kwargs)
    data["info"]["teams"] = [
        {"teamId": 100, "objectives": {"dragon": {"kills": 2}, "horde": {"kills": 3}}},
        {
            "teamId": 200,
            "objectives": {"dragon": {"kills": 3}, "baron": {"kills": 2}, "riftHerald": {"kills": 1}},
        },
    ]
    return Match.from_api(data)


def _score(match: Match, puuid: str, **changes) -> float:
    """Note du joueur, après avoir changé certaines de ses stats."""
    parts = tuple(replace(p, **changes) if p.puuid == puuid else p for p in match.participants)
    match = replace(match, participants=parts)
    score = match.score(match.participant(puuid))
    assert score is not None
    return score


def test_note_proche_de_dpm() -> None:
    assert _score(_match(), "w3") == pytest.approx(8.2, abs=0.7)  # 82,23 sur dpm.lol


@pytest.mark.parametrize(
    "worse",
    [
        {"kills": 5}, {"deaths": 10}, {"assists": 6}, {"cs": 150}, {"gold": 15000}, {"xp": 14000},
        {"vision": 10}, {"damage": 20000}, {"objective_damage": 0}, {"turrets": 0}, {"solo_kills": 0},
        {"plates": 0}, {"cs_10": 30}, {"cs_lead": 0}, {"win": False},
    ],
)  # fmt: skip
def test_chaque_critere_compte(worse) -> None:
    match = _match()
    assert _score(match, "w3", **worse) < _score(match, "w3")


def test_note_entre_0_et_10() -> None:
    match = _match()
    assert _score(match, "w3", kills=60) == 10
    assert _score(match, "l0", deaths=40) == 0


def test_bonne_note_felicitee_a_partir_de_8_5() -> None:
    """Beaucoup de gagnants ont 7,5 sur la Faille : ce n'est pas encore un carry."""
    match = _match()
    good, average = match.participant("w3"), match.participant("w1")
    assert _score(match, "w3") >= 8.5 and match.performance(good) == "good"
    assert 7.5 <= _score(match, "w1") < 8.5 and match.performance(average) is None


def test_objectifs_de_l_equipe() -> None:
    match = _match()
    assert _score(match, "w0") > _score(replace(match, objectives={}), "w0")


def test_sans_les_cinq_postes_ancien_calcul() -> None:
    """ARAM, ou joueur sans poste : pas d'adversaire direct, toute la partie est notée autrement."""
    match = _match()
    assert rating.is_rated(match)
    parts = (replace(match.participants[0], position=""), *match.participants[1:])
    unknown = replace(match, participants=parts)
    assert not rating.is_rated(unknown)
    assert unknown.score(unknown.participant("w3")) is not None
