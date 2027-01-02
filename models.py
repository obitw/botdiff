"""Structures de données typées construites à partir des réponses de l'API Riot."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Any

import rating

# Une partie de moins de 4 minutes est considérée comme un remake.
REMAKE_MAX_DURATION = 240
QUEUE_RANKED_SOLO = 420
QUEUE_RANKED_FLEX = 440
RANKED_QUEUES = frozenset({QUEUE_RANKED_SOLO, QUEUE_RANKED_FLEX})
# Modes qui ont leurs propres phrases (messages/<langue>/<clé>_<mode>.txt).
MODE_RANKED, MODE_ARAM, MODE_ARENA = "ranked", "aram", "arena"
ARAM_QUEUES = frozenset({100, 450, 720, 2400})  # ARAM, ARAM Clash, ARAM du chaos
ARENA_QUEUES = frozenset({1700, 1710, 1750})
# Riot ne publie jamais ces parties une fois finies (absentes de l'historique, 403 par leur ID) : ARAM du chaos
# et League Classic. Le bot les voit commencer, mais ne saura pas qui a gagné.
HIDDEN_RESULT_QUEUES = frozenset({2400, *range(4300, 4322)})
# En Arène, les 4 premières places (sur 8 équipes) comptent comme une victoire.
ARENA_WIN_PLACEMENT = 4

# Performance d'un joueur dans sa partie (phrases de l'alerte : voir Match.performance).
PERF_GOOD, PERF_BAD = "good", "bad"
PERF_MIN_TEAM = 3  # en dessous, les parts de l'équipe ne veulent rien dire
GOOD_MIN_SCORE = 7.5  # note sur 10 (Match.score) : une telle partie est bonne, quelles que soient les parts
GOOD_MIN_RIFT_SCORE = 8.5  # pareil sur la Faille, où les notes montent plus haut (rating.py)
GOOD_MIN_KDA = 2.5
GOOD_KILL_SHARE = 0.35  # part des kills de l'équipe
GOOD_DAMAGE_SHARE = 0.27  # part des dégâts de l'équipe (20 % = la moyenne à cinq)
GOOD_SUPPORT_KDA = 4.0
GOOD_SUPPORT_PARTICIPATION = 0.6  # (kills + assists) / kills de l'équipe
BAD_MAX_KDA = 1.5
BAD_MIN_DEATHS = 6
BAD_DAMAGE_SHARE = 0.22  # au-dessus, beaucoup de morts mais un vrai apport : ni bon ni mauvais

# Note sur 10 hors de la Faille (Match.score) : poids de chaque critère, puis bonus ou malus du résultat.
SCORE_KDA, SCORE_PARTICIPATION, SCORE_IMPACT, SCORE_SURVIVAL = 0.35, 0.2, 0.25, 0.2
SCORE_RESULT = 0.5
SCORE_AVERAGE_KDA = 3.0  # ce KDA vaut la moitié des points du critère
SUPPORT_VISION_SHARE = 0.4  # part habituelle d'un support dans la vision de son équipe
BOT_PUUID = "BOT"  # joueurs des parties Coop vs IA


def game_mode_of(queue_id: int, game_mode: str = "") -> str | None:
    """Mode de la partie pour le choix des phrases : classée, ARAM, Arène ou autre (None)."""
    if queue_id in RANKED_QUEUES:
        return MODE_RANKED
    if queue_id in ARAM_QUEUES or game_mode == "ARAM":
        return MODE_ARAM
    if queue_id in ARENA_QUEUES or game_mode == "CHERRY":
        return MODE_ARENA
    return None


def split_riot_id(name: str, tag: str | None) -> tuple[str, str | None]:
    """Sépare « Pseudo#TAG » (un pseudo ne contient jamais de #). Un tag donné à part l'emporte."""
    name, _, end = name.partition("#")
    tag = (tag or "").strip().removeprefix("#") or end
    return name.strip(), tag.strip() or None


def name_key(text: str) -> str:
    """Pseudo ou tag réduit à ce que Riot compare : sans casse (accents compris) ni espaces.

    « hideonbush » = « Hide on bush », « élan » = « Élan ». À utiliser partout où l'on compare un pseudo
    tapé : le LOWER() de SQLite ne connaît que l'ASCII (voir riot_key dans database.py).
    """
    return "".join(unicodedata.normalize("NFC", text).split()).casefold()


def riot_key(riot_id: str, tag: str) -> str:
    return f"{name_key(riot_id)}#{name_key(tag)}"


@dataclass(frozen=True)
class PlayerRef:
    """Un joueur identifié par son Riot ID et son PUUID."""

    riot_id: str
    tag: str
    puuid: str
    discord_id: int | None = field(default=None, compare=False)  # membre Discord lié au compte

    @property
    def display(self) -> str:
        return f"{self.riot_id}#{self.tag}"

    def label(self, signed: bool = False) -> str:
        """Nom du joueur dans une alerte : le membre lié au compte, sinon le Riot ID.

        `signed` : l'alerte est envoyée au nom du joueur (webhooks.py), son tag est déjà affiché au-dessus.
        À envoyer sans notifier (allowed_mentions), comme le fait card_message.
        """
        if self.discord_id:
            return f"<@{self.discord_id}>"
        return self.riot_id if signed else self.display

    def cited(self, signed: bool = False) -> str:
        """Pareil, le Riot ID en gras."""
        return self.label(signed) if self.discord_id else f"**{self.label(signed)}**"

    def same_name(self, other: PlayerRef) -> bool:
        """Même Riot ID à la casse et aux espaces près (voir name_key)."""
        return riot_key(self.riot_id, self.tag) == riot_key(other.riot_id, other.tag)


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
    # Pour la note (rating.py).
    xp: int = 0
    objective_damage: int = 0
    turrets: int = 0
    solo_kills: int = 0
    plates: int = 0
    cs_10: int = 0  # sbires à 10 minutes
    cs_lead: float = 0  # plus grande avance en CS sur l'adversaire direct
    damage_taken: int = 0
    jungle_10: float = 0  # CS de jungle à 10 minutes
    first_crabs: int = 0  # carapateurs de l'apparition initiale
    crabs: int = 0
    ally_kills: int = 0  # kills faits avec un allié
    largest_multi_kill: int = 0  # 3 = triple, 5 = penta
    pentas: int = 0

    @property
    def kda(self) -> float:
        return (self.kills + self.assists) / max(self.deaths, 1)

    @classmethod
    def from_api(cls, p: dict[str, Any]) -> Participant:
        placement = p.get("placement") or p.get("subteamPlacement") or 0
        win = placement <= ARENA_WIN_PLACEMENT if placement else bool(p.get("win", False))
        challenges = p.get("challenges") or {}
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
            xp=p.get("champExperience", 0),
            objective_damage=p.get("damageDealtToObjectives", 0),
            turrets=p.get("turretTakedowns", 0),
            solo_kills=challenges.get("soloKills", 0),
            plates=challenges.get("turretPlatesTaken", 0),
            cs_10=challenges.get("laneMinionsFirst10Minutes", 0),
            cs_lead=challenges.get("maxCsAdvantageOnLaneOpponent", 0),
            damage_taken=p.get("totalDamageTaken", 0),
            jungle_10=challenges.get("jungleCsBefore10Minutes", 0),
            first_crabs=challenges.get("initialCrabCount", 0),
            crabs=challenges.get("scuttleCrabKills", 0),
            ally_kills=challenges.get("pickKillWithAlly", 0),
            largest_multi_kill=p.get("largestMultiKill", 0),
            pentas=p.get("pentaKills", 0),
        )


@dataclass(frozen=True)
class Match:
    match_id: str
    queue_id: int
    duration: int  # secondes
    participants: tuple[Participant, ...]
    ended_at: int | None = None  # horodatage Unix (secondes) de la fin de partie
    game_mode: str = ""  # gameMode de Riot : CLASSIC, ARAM, CHERRY (Arène)…
    # Équipe → objectifs pris, avec les noms de Riot (dragon, baron…).
    objectives: dict[int, dict[str, int]] = field(default_factory=dict, hash=False)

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
            objectives={
                team.get("teamId", 0): {k: v.get("kills", 0) for k, v in team.get("objectives", {}).items()}
                for team in info.get("teams", [])
            },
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

    def performance(self, participant: Participant) -> str | None:
        """PERF_GOOD (a porté l'équipe), PERF_BAD (beaucoup de morts, peu d'apport) ou None (entre les deux).

        Comparée à l'équipe : un KDA seul ne dit pas qui a fait la partie. Une très bonne note suffit : un
        13/0 dans une équipe où tout le monde a tué n'a pas une grosse part des kills. None aussi en Arène
        et dans un remake, où ces parts ne veulent rien dire.
        """
        p = participant
        team = [x for x in self.participants if x.team_id == p.team_id]
        if self.is_arena or self.is_remake(p) or len(team) < PERF_MIN_TEAM:
            return None
        if (self.score(p) or 0) >= (GOOD_MIN_RIFT_SCORE if rating.is_rated(self) else GOOD_MIN_SCORE):
            return PERF_GOOD
        team_kills = max(sum(x.kills for x in team), 1)
        damage_share = p.damage / max(sum(x.damage for x in team), 1)
        if p.kda >= GOOD_MIN_KDA:
            support = (
                p.position == "UTILITY"
                and p.kda >= GOOD_SUPPORT_KDA
                and (p.kills + p.assists) / team_kills >= GOOD_SUPPORT_PARTICIPATION
            )
            if p.kills / team_kills >= GOOD_KILL_SHARE or damage_share >= GOOD_DAMAGE_SHARE or support:
                return PERF_GOOD
        elif p.kda < BAD_MAX_KDA and p.deaths >= BAD_MIN_DEATHS and damage_share < BAD_DAMAGE_SHARE:
            return PERF_BAD
        return None

    def score(self, participant: Participant) -> float | None:
        """Note sur 10 ; un joueur moyen est autour de 5. Sur la Faille : voir rating.py.

        Ailleurs (ARAM…), comparée à l'équipe : KDA, participation aux kills, dégâts et part des morts.

        None là où les parts de l'équipe ne veulent rien dire : Arène, remake, équipe trop petite ou seule.
        """
        p = participant
        teams = [[x for x in self.participants if x.team_id == tid] for tid in self._team_ids()]
        if self.is_arena or self.is_remake(p) or len(teams) < 2 or min(map(len, teams)) < PERF_MIN_TEAM:
            return None
        if rating.is_rated(self):
            return rating.rift_score(self, p)
        team = next(team for team in teams if team[0].team_id == p.team_id)

        def share(attr: str) -> float:
            return getattr(p, attr) / max(sum(getattr(x, attr) for x in team), 1)

        # 0,5 pour une part égale à celle des autres, 1 à partir du double.
        impact = share("damage") * len(team) / 2
        if p.position == "UTILITY":
            impact = max(impact, share("vision") / SUPPORT_VISION_SHARE / 2)
        participation = (p.kills + p.assists) / max(sum(x.kills for x in team), 1)
        points = (
            SCORE_KDA * p.kda / (p.kda + SCORE_AVERAGE_KDA)
            + SCORE_PARTICIPATION * min(participation, 1)
            + SCORE_IMPACT * min(impact, 1)
            + SCORE_SURVIVAL * max(1 - share("deaths") * len(team) / 2, 0)
        )
        return round(min(max(10 * points + (SCORE_RESULT if p.win else -SCORE_RESULT), 0), 10), 1)

    def _by_score(self) -> list[Participant]:
        """De la meilleure à la pire note, les deux équipes confondues (à égalité, le moins de morts d'abord)."""
        scores = [(s, -p.deaths, i) for i, p in enumerate(self.participants)
                  if p.puuid != BOT_PUUID and (s := self.score(p)) is not None]  # fmt: skip
        return [self.participants[i] for _, _, i in sorted(scores, reverse=True)]

    def worst_player(self) -> Participant | None:
        ranked = self._by_score()
        return ranked[-1] if ranked else None

    def place(self, participant: Participant) -> int | None:
        """Place du joueur dans la partie d'après sa note : 1 pour le meilleur. None s'il n'a pas de note."""
        ranked = self._by_score()
        return ranked.index(participant) + 1 if participant in ranked else None

    def opponent(self, participant: Participant) -> Participant | None:
        """Adversaire au même poste ; None sans poste (ARAM, Arène), contre un bot ou dans un remake."""
        p = participant
        if not p.position or self.is_remake(p):
            return None
        rivals = [x for x in self.participants if x.team_id != p.team_id and x.position == p.position]
        return rivals[0] if len(rivals) == 1 and rivals[0].puuid != BOT_PUUID else None

    def _team_ids(self) -> list[int]:
        return sorted({p.team_id for p in self.participants})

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
    def result_hidden(self) -> bool:
        return self.queue_id in HIDDEN_RESULT_QUEUES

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
