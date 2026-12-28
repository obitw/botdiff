"""Objectifs de rang : distance au rang visé, progression et ton des rappels.

Les rangs sont comparés en LP cumulés depuis Iron IV (voir Rank.total_lp) : une division vaut
100 LP, et Master, Grandmaster et Challenger partagent une seule échelle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum

from database import TrackedPlayer
from leaderboard import TIMEZONE
from ranks import APEX_TIERS, Rank, short_label

# Grandmaster et Challenger dépendent de seuils de LP qui bougent : on s'arrête à Master.
GOAL_TIERS = ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER")
DIVISIONS = ("IV", "III", "II", "I")

LP_PER_WIN = 20  # gain moyen estimé d'une victoire

# Réaction à /goal set selon la distance en LP (100 LP = une division), du plus sage au plus fou.
SET_COMMENT_LEVELS = (
    (100, "goal_set_easy"),
    (400, "goal_set_reasonable"),
    (800, "goal_set_ambitious"),
    (1400, "goal_set_hopeful"),
    (2000, "goal_set_crazy"),
)
SET_COMMENT_MAX = "goal_set_delusional"
UNRANKED_CRAZY_FROM = "DIAMOND"  # non classé qui vise Diamond ou plus : « t'es fou »
RUSH_WINS_PER_DAY = 8  # au-delà, la date limite est intenable
CLOSE_LP = 100  # moins d'une division : « tout proche »
ON_TRACK_PERCENT = 0.5
INACTIVE_DAYS = 3
DEADLINE_WARNING_DAYS = 7
DAY_SECONDS = 86_400


class GoalStatus:
    ACTIVE = "active"
    ACHIEVED = "achieved"
    FAILED = "failed"


class State(Enum):
    UNRANKED = "unranked"
    REACHED = "reached"
    BELOW_START = "below_start"
    CLOSE = "close"
    ON_TRACK = "on_track"
    FAR = "far"


@dataclass(frozen=True)
class Goal:
    puuid: str
    guild_id: int
    target_tier: str
    target_division: str
    start_lp: int | None  # LP cumulés au départ (None : pas encore classé)
    last_lp: int | None  # LP cumulés au dernier rappel quotidien
    deadline: date | None
    created_at: int
    last_played_at: int  # dernière classée Solo/Duo (ou création de l'objectif)
    status: str = GoalStatus.ACTIVE
    achieved_at: int | None = None
    close_alert_sent: bool = False

    @classmethod
    def from_row(cls, row: dict) -> Goal:
        row = dict(row)
        row["deadline"] = date.fromisoformat(row["deadline"]) if row["deadline"] else None
        row["close_alert_sent"] = bool(row["close_alert_sent"])
        return cls(**row)

    @property
    def target(self) -> Rank:
        division = "I" if self.target_tier in APEX_TIERS else self.target_division
        return Rank(self.target_tier, division, 0)

    @property
    def target_lp(self) -> int:
        total = self.target.total_lp
        assert total is not None
        return total


def total_lp(rank: Rank | None) -> int | None:
    """LP cumulés d'un rang (LP inconnus comptés à 0), None si pas classé."""
    if rank is None:
        return None
    return replace(rank, lp=rank.lp or 0).total_lp


def player_rank(player: TrackedPlayer) -> Rank | None:
    """Rang Solo/Duo enregistré pour ce joueur (mis à jour après chaque classée)."""
    if not (player.solo_tier and player.solo_rank):
        return None
    return Rank(player.solo_tier, player.solo_rank, player.solo_lp)


def target_label(tier: str, division: str, lang: str) -> str:
    return short_label(Rank(tier, division), lang)


def rank_label(rank: Rank, lang: str) -> str:
    """« Or II 40 LP », « Maître 120 LP »."""
    return f"{short_label(rank, lang)} {rank.lp or 0} LP"


def set_comment_key(current_lp: int | None, target_lp: int, days_left: int | None) -> str:
    """Clé de la réaction à /goal set : distance, joueur non classé ou date limite intenable."""
    if current_lp is None:
        crazy = target_lp >= GOAL_TIERS.index(UNRANKED_CRAZY_FROM) * 400
        return "goal_set_unranked_crazy" if crazy else "goal_set_unranked"
    distance = target_lp - current_lp
    if days_left is not None and math.ceil(distance / LP_PER_WIN) > RUSH_WINS_PER_DAY * max(days_left, 1):
        return "goal_set_rush"
    return next((key for limit, key in SET_COMMENT_LEVELS if distance <= limit), SET_COMMENT_MAX)


def parse_deadline(text: str, today: date) -> date:
    """« 31/12 », « 31/12/2026 » ou « 2026-12-31 ». Lève ValueError si la date est invalide."""
    text = text.strip()
    if "-" in text:
        return date.fromisoformat(text)
    parts = [int(p) for p in text.split("/")]
    if len(parts) == 2:
        day, month = parts
        deadline = date(today.year, month, day)
        return deadline if deadline >= today else date(today.year + 1, month, day)
    if len(parts) == 3:
        day, month, year = parts
        return date(year + 2000 if year < 100 else year, month, day)
    raise ValueError(text)


@dataclass(frozen=True)
class Progress:
    goal: Goal
    current: Rank | None
    state: State
    remaining_lp: int | None
    percent: float | None
    daily_delta: int | None  # variation depuis le dernier rappel
    inactive_days: int
    days_left: int | None  # None : pas de date limite

    @property
    def wins_needed(self) -> int:
        return math.ceil((self.remaining_lp or 0) / LP_PER_WIN)

    @property
    def current_lp(self) -> int | None:
        return total_lp(self.current)


def evaluate(goal: Goal, current: Rank | None, now: datetime) -> Progress:
    today = now.astimezone(TIMEZONE).date()
    days_left = (goal.deadline - today).days if goal.deadline else None
    inactive_days = max(0, (int(now.timestamp()) - goal.last_played_at) // DAY_SECONDS)

    current_lp = total_lp(current)
    if current_lp is None:
        return Progress(goal, None, State.UNRANKED, None, None, None, inactive_days, days_left)

    target = goal.target_lp
    start = goal.start_lp if goal.start_lp is not None else current_lp
    remaining = max(0, target - current_lp)
    percent = 1.0 if target <= start else (current_lp - start) / (target - start)
    delta = current_lp - goal.last_lp if goal.last_lp is not None else None

    if current_lp >= target:
        state = State.REACHED
    elif current_lp < start:
        state = State.BELOW_START
    elif remaining <= CLOSE_LP:
        state = State.CLOSE
    elif percent >= ON_TRACK_PERCENT:
        state = State.ON_TRACK
    else:
        state = State.FAR
    return Progress(goal, current, state, remaining, percent, delta, inactive_days, days_left)
