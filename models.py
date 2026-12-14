"""Structures de données typées construites à partir des réponses de l'API Riot."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Une partie de moins de 4 minutes est considérée comme un remake.
REMAKE_MAX_DURATION = 240
QUEUE_RANKED_SOLO = 420
QUEUE_RANKED_FLEX = 440
RANKED_QUEUES = frozenset({QUEUE_RANKED_SOLO, QUEUE_RANKED_FLEX})
# Modes qui ont leurs propres phrases (messages/<langue>/<clé>_<mode>.txt).
MODE_RANKED, MODE_ARAM, MODE_ARENA = "ranked", "aram", "arena"
ARAM_QUEUES = frozenset({100, 450, 720, 2400})  # ARAM, ARAM Clash, ARAM du chaos
ARENA_QUEUES = frozenset({1700, 1710, 1750})
# En Arène, les 4 premières places (sur 8 équipes) comptent comme une victoire.
ARENA_WIN_PLACEMENT = 4


def game_mode_of(queue_id: int, game_mode: str = "") -> str | None:
    """Mode de la partie pour le choix des phrases : classée, ARAM, Arène ou autre (None)."""
    if queue_id in RANKED_QUEUES:
        return MODE_RANKED
    if queue_id in ARAM_QUEUES or game_mode == "ARAM":
        return MODE_ARAM
    if queue_id in ARENA_QUEUES or game_mode == "CHERRY":
        return MODE_ARENA
    return None


@dataclass(frozen=True)
class PlayerRef:
    """Un joueur identifié par son Riot ID et son PUUID."""

    riot_id: str
    tag: str
    puuid: str

    @property
    def display(self) -> str:
        return f"{self.riot_id}#{self.tag}"


@dataclass(frozen=True)
class Participant:
    puuid: str
    name: str
    champion: str
    team_id: int
    win: bool
    kills: int
    deaths: int
    assists: int
    cs: int
    damage: int
    vision: int
    items: tuple[int, ...]
    spells: tuple[int, int]
    early_surrender: bool
    gold: int = 0
    position: str = ""  # TOP, JUNGLE, MIDDLE, BOTTOM, UTILITY ; vide hors Faille
    tag: str = ""  # tag du Riot ID au moment de la partie (vide si Riot ne le donne pas)
    placement: int = 0  # place finale en Arène (1 à 8) ; 0 ailleurs

    @property
    def kda(self) -> float:
        return (self.kills + self.assists) / max(self.deaths, 1)

    @classmethod
    def from_api(cls, p: dict[str, Any]) -> Participant:
        placement = p.get("placement") or p.get("subteamPlacement") or 0
        win = placement <= ARENA_WIN_PLACEMENT if placement else bool(p.get("win", False))
        return cls(
            puuid=p["puuid"],
            name=p.get("riotIdGameName") or p.get("summonerName") or "Inconnu",
            champion=p.get("championName", "Inconnu"),
            team_id=p.get("teamId", 0),
            win=win,
            kills=p.get("kills", 0),
            deaths=p.get("deaths", 0),
            assists=p.get("assists", 0),
            cs=p.get("totalMinionsKilled", 0) + p.get("neutralMinionsKilled", 0),
            damage=p.get("totalDamageDealtToChampions", 0),
            vision=p.get("visionScore", 0),
            items=tuple(p[f"item{i}"] for i in range(7) if p.get(f"item{i}")),
            spells=(p.get("summoner1Id", 0), p.get("summoner2Id", 0)),
            early_surrender=bool(p.get("gameEndedInEarlySurrender", False)),
            gold=p.get("goldEarned", 0),
            position=p.get("teamPosition") or "",
            tag=p.get("riotIdTagline") or "",
            placement=placement,
        )


@dataclass(frozen=True)
class Match:
    match_id: str
    queue_id: int
    duration: int  # secondes
    participants: tuple[Participant, ...]
    ended_at: int | None = None  # horodatage Unix (secondes) de la fin de partie
    game_mode: str = ""  # gameMode de Riot : CLASSIC, ARAM, CHERRY (Arène)…

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Match:
        info = data["info"]
        return cls(
            match_id=data.get("metadata", {}).get("matchId", ""),
            queue_id=info.get("queueId", 0),
            game_mode=info.get("gameMode", ""),
            duration=info.get("gameDuration", 0),
            participants=tuple(Participant.from_api(p) for p in info.get("participants", [])),
            ended_at=_end_timestamp(info),
        )

    def participant(self, puuid: str) -> Participant | None:
        return next((p for p in self.participants if p.puuid == puuid), None)

    def is_remake(self, participant: Participant) -> bool:
        return participant.early_surrender or self.duration < REMAKE_MAX_DURATION

    @property
    def is_ranked_solo(self) -> bool:
        return self.queue_id == QUEUE_RANKED_SOLO

    @property
    def is_ranked(self) -> bool:
        """Partie classée (Solo/Duo ou Flex) : les messages peuvent parler de LP et de climb."""
        return self.queue_id in RANKED_QUEUES

    @property
    def mode(self) -> str | None:
        return game_mode_of(self.queue_id, self.game_mode)

    @property
    def is_arena(self) -> bool:
        return self.mode == MODE_ARENA


# Parties en cours sans alerte : personnalisées, outil d'entraînement, tutoriels.
LIVE_IGNORED_GAME_TYPES = frozenset({"CUSTOM_GAME", "TUTORIAL_GAME"})
LIVE_IGNORED_GAME_MODES = frozenset({"PRACTICETOOL", "TUTORIAL"})


@dataclass(frozen=True)
class LiveParticipant:
    puuid: str
    champion_id: int
    team_id: int


@dataclass(frozen=True)
class LiveGame:
    """Partie en cours, d'après Spectator-V5."""

    game_id: int
    queue_id: int
    game_type: str
    game_mode: str
    participants: tuple[LiveParticipant, ...]
    started_at: int | None = None  # horodatage Unix (secondes) ; None pendant l'écran de chargement

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> LiveGame:
        start = data.get("gameStartTime") or 0
        return cls(
            game_id=data.get("gameId", 0),
            queue_id=data.get("gameQueueConfigId", 0),
            game_type=data.get("gameType", ""),
            game_mode=data.get("gameMode", ""),
            participants=tuple(
                LiveParticipant(
                    puuid=p.get("puuid") or "",
                    champion_id=p.get("championId", 0),
                    team_id=p.get("teamId", 0),
                )
                for p in data.get("participants", [])
            ),
            started_at=start // 1000 if start > 0 else None,
        )

    def participant(self, puuid: str) -> LiveParticipant | None:
        return next((p for p in self.participants if p.puuid == puuid), None)

    @property
    def is_ranked(self) -> bool:
        return self.queue_id in RANKED_QUEUES

    @property
    def is_ranked_solo(self) -> bool:
        return self.queue_id == QUEUE_RANKED_SOLO

    @property
    def mode(self) -> str | None:
        return game_mode_of(self.queue_id, self.game_mode)

    @property
    def worth_an_alert(self) -> bool:
        return (
            self.queue_id != 0
            and self.game_type not in LIVE_IGNORED_GAME_TYPES
            and self.game_mode not in LIVE_IGNORED_GAME_MODES
        )


def _end_timestamp(info: dict[str, Any]) -> int | None:
    """Fin de partie en secondes Unix, à partir des horodatages Riot (millisecondes)."""
    if end := info.get("gameEndTimestamp"):
        return end // 1000
    if start := info.get("gameStartTimestamp"):
        return start // 1000 + info.get("gameDuration", 0)
    return None


def match_sort_key(match_id: str) -> int:
    """Clé de tri chronologique d'un match ID (format REGION_NUMERO)."""
    try:
        return int(match_id.rsplit("_", 1)[1])
    except (IndexError, ValueError):
        return 0
