"""Récap de l'année d'un serveur : calculs, sans Discord ni réseau."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import combinations

from models import PlayerRef
from ranks import Rank

MIN_GAMES_DUO = 10  # sur un an, un duo de quelques parties ne dit rien


@dataclass(frozen=True)
class YearGame:
    puuid: str
    match_id: str
    win: bool
    deaths: int
    pentas: int
    champion: str
    team_id: int
    duration: int
    ended_at: int


@dataclass
class PlayerYear:
    ref: PlayerRef
    solo: Rank | None = None
    flex: Rank | None = None
    games: int = 0
    wins: int = 0
    deaths: int = 0
    pentas: int = 0
    playtime: int = 0  # secondes
    losing_streak: int = 0  # la pire de l'année

    @property
    def winrate(self) -> float:
        return self.wins / self.games if self.games else 0.0


@dataclass(frozen=True)
class Duo:
    players: tuple[PlayerRef, PlayerRef]
    wins: int
    losses: int


@dataclass(frozen=True)
class TopChampion:
    key: str
    games: int
    wins: int


@dataclass(frozen=True)
class Recap:
    players: list[PlayerYear] = field(default_factory=list)  # du meilleur rang final au moins bon
    champion: TopChampion | None = None
    cursed_duo: Duo | None = None

    @property
    def games(self) -> int:
        return sum(p.games for p in self.players)

    @property
    def winrate(self) -> float:
        return sum(p.wins for p in self.players) / self.games if self.games else 0.0

    @property
    def playtime(self) -> int:
        return sum(p.playtime for p in self.players)

    @property
    def pentas(self) -> int:
        return sum(p.pentas for p in self.players)

    def top(self, stat: str) -> PlayerYear | None:
        """Le joueur qui a le plus de `stat` (à égalité, en moins de parties). None si personne n'en a."""
        best = max(self.players, key=lambda p: (getattr(p, stat), -p.games), default=None)
        return best if best is not None and getattr(best, stat) else None


def compute_recap(
    refs: list[PlayerRef], games: list[YearGame], ranks: dict[str, tuple[Rank | None, Rank | None]]
) -> Recap:
    """`ranks` : PUUID → rang final (Solo/Duo, Flex). Les joueurs sans partie sont omis."""
    players = {ref.puuid: PlayerYear(ref, *ranks.get(ref.puuid, (None, None))) for ref in refs}
    streaks: Counter[str] = Counter()
    champions: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # parties, victoires
    teams: dict[tuple[str, int], list[YearGame]] = defaultdict(list)
    for game in sorted(games, key=lambda g: g.ended_at):
        player = players.get(game.puuid)
        if player is None:
            continue
        player.games += 1
        player.wins += game.win
        player.deaths += game.deaths
        player.pentas += game.pentas
        player.playtime += game.duration
        streaks[game.puuid] = 0 if game.win else streaks[game.puuid] + 1
        player.losing_streak = max(player.losing_streak, streaks[game.puuid])
        champions[game.champion][0] += 1
        champions[game.champion][1] += game.win
        teams[game.match_id, game.team_id].append(game)

    def order(player: PlayerYear) -> tuple[bool, int, int]:
        """Les non classés à la fin, du plus gros joueur au plus petit."""
        rank = player.solo
        total = Rank(rank.tier, rank.division, rank.lp or 0).total_lp if rank else None
        return rank is not None, total or 0, player.games

    top = max(champions.items(), key=lambda item: (item[1][0], item[1][1]), default=None)
    return Recap(
        players=sorted((p for p in players.values() if p.games), key=order, reverse=True),
        champion=TopChampion(top[0], *top[1]) if top else None,
        cursed_duo=_cursed_duo(teams.values(), players),
    )


def _cursed_duo(teams: Iterable[list[YearGame]], players: dict[str, PlayerYear]) -> Duo | None:
    """La paire de la même équipe avec le pire taux de victoire, sous 50 %."""
    records: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])  # victoires, défaites
    for team in teams:
        for a, b in combinations(sorted(team, key=lambda g: g.puuid), 2):
            records[a.puuid, b.puuid][0 if a.win else 1] += 1
    cursed = [
        (wins / (wins + losses), -losses, pair)
        for pair, (wins, losses) in records.items()
        if wins + losses >= MIN_GAMES_DUO and losses > wins
    ]
    if not cursed:
        return None
    pair = min(cursed)[2]
    a, b = sorted((players[puuid].ref for puuid in pair), key=lambda ref: ref.display.lower())
    return Duo((a, b), *records[pair])
