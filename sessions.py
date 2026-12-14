"""Sessions de jeu : découpage des parties d'un joueur en sessions, et verdict de chaque session.

Une session est une suite de parties séparées par moins de SESSION_GAP d'inactivité
(entre la fin d'une partie et le début de la suivante). Elle est terminée quand le joueur
n'a rien relancé depuis SESSION_GAP ; le bot en poste alors le récap (dès MIN_GAMES
partie).

Le verdict raconte la soirée à partir de l'ordre des victoires et des défaites
(« il fallait s'arrêter après 2 parties », « remontada »…), pas seulement du bilan.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Container
from dataclasses import dataclass

from models import RANKED_QUEUES, Match

SESSION_GAP = 2 * 60 * 60  # 2 h sans partie : la session est finie
MIN_GAMES = 1  # en dessous, pas de récap
MAX_AGE = 12 * 60 * 60  # session finie depuis plus longtemps (bot arrêté) : pas de récap
DEFAULT_GAME_DURATION = 30 * 60  # durée supposée des parties enregistrées sans durée
MARATHON_GAMES = 8  # à partir de là, une ligne de plus sur l'endurance
MAX_RESULT_ICONS = 20


@dataclass(frozen=True)
class SessionGame:
    """Une partie d'une session (stats à None pour les parties enregistrées sans elles)."""

    match_id: str
    win: bool
    ended_at: int
    duration: int | None = None
    champion: str | None = None
    kills: int | None = None
    deaths: int | None = None
    assists: int | None = None
    lp_delta: int | None = None
    queue_id: int | None = None  # None pour les parties enregistrées avant qu'on garde la file

    @property
    def started_at(self) -> int:
        return self.ended_at - (self.duration or DEFAULT_GAME_DURATION)


@dataclass(frozen=True)
class Verdict:
    """Clé du message à variantes (MESSAGE_VARIANTS) et ce qu'il raconte."""

    key: str
    # Partie après laquelle il fallait s'arrêter (« should_have_stopped »), ou le creux (« comeback »).
    turning_point: int = 0
    wins_then: int = 0
    losses_then: int = 0


@dataclass(frozen=True)
class Session:
    games: tuple[SessionGame, ...]

    @property
    def count(self) -> int:
        return len(self.games)

    @property
    def wins(self) -> int:
        return sum(g.win for g in self.games)

    @property
    def losses(self) -> int:
        return self.count - self.wins

    @property
    def balance(self) -> int:
        return self.wins - self.losses

    @property
    def started_at(self) -> int:
        return self.games[0].started_at

    @property
    def ended_at(self) -> int:
        return self.games[-1].ended_at

    @property
    def playtime(self) -> int:
        """Temps passé en partie (secondes), sans compter les files d'attente."""
        return sum(g.duration or DEFAULT_GAME_DURATION for g in self.games)

    @property
    def lp(self) -> int | None:
        """LP gagnés ou perdus sur les parties dont on connaît la variation (None : aucune)."""
        known = [g.lp_delta for g in self.games if g.lp_delta is not None]
        return sum(known) if known else None

    @property
    def is_ranked(self) -> bool:
        """Que des classées : le récap peut parler de LP et de climb."""
        return all(g.queue_id in RANKED_QUEUES for g in self.games)

    @property
    def results(self) -> str:
        icons = "".join("✅" if g.win else "❌" for g in self.games)
        return icons if self.count <= MAX_RESULT_ICONS else icons[:MAX_RESULT_ICONS] + "…"

    def top_champion(self) -> tuple[str, int, int] | None:
        """Champion le plus joué (à égalité, le premier joué), avec ses victoires et défaites."""
        champions = [g.champion for g in self.games if g.champion]
        if not champions:
            return None
        name, _ = Counter(champions).most_common(1)[0]
        played = [g for g in self.games if g.champion == name]
        wins = sum(g.win for g in played)
        return name, wins, len(played) - wins

    def verdict(self) -> Verdict:
        return verdict(self.games)


def verdict(games: tuple[SessionGame, ...] | list[SessionGame]) -> Verdict:
    """Ce que raconte la session, d'après le bilan victoires − défaites partie après partie.

    Par ordre de priorité :
      • une seule partie, gagnée ou perdue ;
      • que des victoires / que des défaites ;
      • il fallait s'arrêter : le bilan est retombé d'au moins 3 depuis son meilleur moment,
        alors qu'il était positif (2 V puis 4 D, 3 V puis 3 D…) ;
      • remontada : le bilan est remonté d'au moins 3 depuis son pire moment, pour finir positif ;
      • sinon, selon le bilan final : positif, nul, négatif.
    """
    wins = sum(g.win for g in games)
    if len(games) == 1:
        return Verdict("session_one_win" if wins else "session_one_loss")
    if wins == len(games):
        return Verdict("session_flawless")
    if wins == 0:
        return Verdict("session_disaster")

    balance, running = 0, []
    for game in games:
        balance += 1 if game.win else -1
        running.append(balance)
    final = running[-1]

    peak = max(running)
    if peak >= 1 and final <= peak - 3:
        at = running.index(peak) + 1  # première fois qu'il atteint son meilleur bilan
        won = sum(g.win for g in games[:at])
        return Verdict("session_should_have_stopped", at, won, at - won)

    trough = min(running)
    if trough <= -2 and final >= trough + 3 and final >= 1:
        at = running.index(trough) + 1
        won = sum(g.win for g in games[:at])
        return Verdict("session_comeback", at, won, at - won)

    if final > 0:
        return Verdict("session_good")
    if final == 0:
        return Verdict("session_even")
    return Verdict("session_bad")


def split_sessions(games: list[SessionGame]) -> list[Session]:
    """Regroupe des parties (dans n'importe quel ordre) en sessions."""
    sessions: list[list[SessionGame]] = []
    for game in sorted(games, key=lambda g: g.ended_at):
        if sessions and game.started_at - sessions[-1][-1].ended_at <= SESSION_GAP:
            sessions[-1].append(game)
        else:
            sessions.append([game])
    return [Session(tuple(s)) for s in sessions]


def finished_sessions(games: list[SessionGame], now: float) -> list[Session]:
    """Sessions terminées : toutes sauf la dernière si le joueur peut encore relancer."""
    sessions = split_sessions(games)
    if sessions and now - sessions[-1].ended_at < SESSION_GAP:
        sessions.pop()
    return sessions


def worth_a_recap(session: Session, now: float) -> bool:
    return session.count >= MIN_GAMES and now - session.ended_at <= MAX_AGE


def games_from_matches(matches: list[Match], puuid: str, counted_queues: Container[int]) -> list[SessionGame]:
    """Parties d'un joueur reconstruites à partir des matchs Riot (pour /test_alert), sans les LP."""
    games = []
    for match in matches:
        p = match.participant(puuid)
        if p is None or match.ended_at is None or match.queue_id not in counted_queues or match.is_remake(p):
            continue
        games.append(
            SessionGame(
                match_id=match.match_id,
                win=p.win,
                ended_at=match.ended_at,
                duration=match.duration,
                champion=p.champion,
                kills=p.kills,
                deaths=p.deaths,
                assists=p.assists,
                queue_id=match.queue_id,
            )
        )
    return games
