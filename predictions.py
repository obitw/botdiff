"""Pronos : les membres votent sur l'issue d'une partie en cours. Sans mise : on ne perd jamais de points."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from models import LiveGame, Match

BLUE, RED = 100, 200
POINTS_RIGHT = 1
POINTS_AGAINST_CROWD = 2  # bon prono alors que la majorité s'est trompée


@dataclass(frozen=True)
class SettledVote:
    user_id: int
    right: bool
    points: int


@dataclass
class Predictor:
    """Bilan d'un membre sur un serveur."""

    user_id: int
    points: int = 0
    right: int = 0
    total: int = 0
    best_streak: int = 0
    _streak: int = 0

    @property
    def rate(self) -> float:
        return self.right / self.total if self.total else 0.0

    def add(self, vote: SettledVote) -> None:
        self.total += 1
        self.points += vote.points
        self.right += vote.right
        self._streak = self._streak + 1 if vote.right else 0
        self.best_streak = max(self.best_streak, self._streak)


def predictable_teams(game: LiveGame, puuids: Iterable[str]) -> set[int]:
    """Équipes des joueurs suivis de cette partie ; vide si l'on ne peut pas voter (Arène, résultat caché par Riot)."""
    if game.result_hidden:
        return set()
    teams = {part.team_id for puuid in puuids if (part := game.participant(puuid)) is not None}
    return teams if game.mode != "arena" and teams <= {BLUE, RED} else set()


def winning_team(match: Match) -> int | None:
    winners = {p.team_id for p in match.participants if p.win}
    return winners.pop() if len(winners) == 1 and winners <= {BLUE, RED} else None


def settle(votes: Mapping[int, int], winner: int) -> list[SettledVote]:
    """Points de chaque membre ; `votes` : membre → équipe choisie."""
    right = sum(team == winner for team in votes.values())
    points = POINTS_AGAINST_CROWD if len(votes) - right > right else POINTS_RIGHT
    return [
        SettledVote(user, team == winner, points if team == winner else 0) for user, team in votes.items()
    ]


def ranking(votes: Iterable[SettledVote]) -> list[Predictor]:
    """Classement d'un serveur ; `votes` du plus ancien au plus récent. À égalité de points : le plus précis."""
    predictors: dict[int, Predictor] = {}
    for vote in votes:
        predictors.setdefault(vote.user_id, Predictor(vote.user_id)).add(vote)
    return sorted(predictors.values(), key=lambda p: (-p.points, -p.rate, -p.best_streak, p.user_id))
