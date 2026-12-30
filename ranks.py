"""Comparaison des rangs et messages de montée / descente."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from i18n import DEFAULT_LANGUAGE, has, t, variant
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO, PlayerRef

TIER_ORDER = {
    "IRON": 0,
    "BRONZE": 1,
    "SILVER": 2,
    "GOLD": 3,
    "PLATINUM": 4,
    "EMERALD": 5,
    "DIAMOND": 6,
    "MASTER": 7,
    "GRANDMASTER": 8,
    "CHALLENGER": 9,
}
DIVISION_ORDER = {"IV": 0, "III": 1, "II": 2, "I": 3}
# Master, Grandmaster et Challenger partagent une seule échelle de LP, sans division.
APEX_TIERS = frozenset({"MASTER", "GRANDMASTER", "CHALLENGER"})
LP_PER_DIVISION = 100
LP_PER_TIER = 4 * LP_PER_DIVISION
APEX_LP = TIER_ORDER["MASTER"] * LP_PER_TIER  # LP cumulés à Master 0 LP


def tier_name(tier: str, lang: str) -> str:
    """« Platine » / « Platinum »."""
    key = f"tier_name_{tier.lower()}"
    return t(lang, key) if has(key) else tier.title()


def rank_value(tier: str, division: str) -> int:
    return TIER_ORDER.get(tier.upper(), 0) * 10 + DIVISION_ORDER.get(division, 0)


# File de partie (queueId) → file de classement de League-V4 (queueType).
LEAGUE_QUEUE_TYPES = {QUEUE_RANKED_SOLO: "RANKED_SOLO_5x5", QUEUE_RANKED_FLEX: "RANKED_FLEX_SR"}


def find_queue(entries: list[dict[str, Any]], queue_id: int) -> dict[str, Any] | None:
    queue_type = LEAGUE_QUEUE_TYPES.get(queue_id)
    return next((e for e in entries if e.get("queueType") == queue_type), None)


def find_solo_queue(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    return find_queue(entries, QUEUE_RANKED_SOLO)


def ranks_from_entries(entries: list[dict[str, Any]]) -> dict[int, Rank]:
    """Rang de chaque file classée (Solo/Duo, Flex) où le joueur est classé."""
    ranks = {}
    for queue_id in LEAGUE_QUEUE_TYPES:
        if (entry := find_queue(entries, queue_id)) is not None:
            ranks[queue_id] = Rank(entry.get("tier", ""), entry.get("rank", ""), entry.get("leaguePoints"))
    return ranks


@dataclass(frozen=True)
class Rank:
    tier: str
    division: str
    lp: int | None = None

    def label(self, lang: str) -> str:
        """« Or II » / « Gold II »."""
        return f"{tier_name(self.tier, lang)} {self.division}"

    @property
    def total_lp(self) -> int | None:
        """LP cumulés depuis Iron IV, pour comparer deux rangs même entre divisions."""
        if self.lp is None:
            return None
        tier = self.tier.upper()
        if tier in APEX_TIERS:
            return APEX_LP + self.lp
        division = DIVISION_ORDER.get(self.division, 0)
        return (TIER_ORDER.get(tier, 0) * 4 + division) * LP_PER_DIVISION + self.lp


def short_label(rank: Rank, lang: str) -> str:
    """« Or II », sans division à partir de Master."""
    return tier_name(rank.tier, lang) if rank.tier.upper() in APEX_TIERS else rank.label(lang)


def rank_from_total(total: int) -> Rank:
    """Inverse de Rank.total_lp. À partir de Master, le tier exact (Grandmaster…) n'est pas connu."""
    if total >= APEX_LP:
        return Rank("MASTER", "I", total - APEX_LP)
    tier, rest = divmod(max(total, 0), LP_PER_TIER)
    division, lp = divmod(rest, LP_PER_DIVISION)
    tiers, divisions = list(TIER_ORDER), list(DIVISION_ORDER)
    return Rank(tiers[tier], divisions[division], lp)


def lp_delta(old: Rank | None, new: Rank | None) -> int | None:
    """LP gagnés (positif) ou perdus (négatif) entre deux rangs, None si inconnu."""
    if old is None or new is None or old.total_lp is None or new.total_lp is None:
        return None
    return new.total_lp - old.total_lp


def lp_line(old: Rank | None, new: Rank, lang: str) -> str:
    """Ligne « LP » de la carte d'une partie classée : variation et rang actuel."""
    if new.lp is None:
        return ""
    current = f"{new.label(lang)}, {new.lp} LP"
    delta = lp_delta(old, new)
    if delta is None:
        return current
    sign = "+" if delta > 0 else "−" if delta < 0 else ""
    return f"**{sign}{abs(delta)} LP** · {current}"


@dataclass(frozen=True)
class LpChange:
    """LP d'un joueur après une classée : rang actuel, et variation si l'ancien rang est connu."""

    old: Rank | None
    new: Rank

    @property
    def delta(self) -> int | None:
        return lp_delta(self.old, self.new)

    def line(self, lang: str) -> str:
        return lp_line(self.old, self.new, lang)


@dataclass(frozen=True)
class RankChange:
    player: PlayerRef
    old: Rank
    new: Rank
    queue_id: int = QUEUE_RANKED_SOLO

    @property
    def promoted(self) -> bool:
        return rank_value(self.new.tier, self.new.division) > rank_value(self.old.tier, self.old.division)

    @property
    def tier_changed(self) -> bool:
        return self.old.tier.upper() != self.new.tier.upper()

    @property
    def key(self) -> str:
        if self.promoted:
            return "tier_up" if self.tier_changed else "rank_up"
        if self.tier_changed:
            return "tier_down"
        return "rank_down_last" if self.below else "rank_down"

    @property
    def below(self) -> str:
        """« PLATINUM » pour Emerald IV : tier juste en dessous. Vide hors division IV, et en Iron."""
        tier = self.new.tier.upper()
        order = TIER_ORDER.get(tier, 0)
        if self.new.division != "IV" or tier in APEX_TIERS or order == 0:
            return ""
        return list(TIER_ORDER)[order - 1]

    def label(self, rank: Rank, lang: str) -> str:
        """« Or II », ou « Or II (Flex) » pour le rang Flex."""
        if self.queue_id == QUEUE_RANKED_FLEX:
            return t(lang, "rank_flex", rank=rank.label(lang))
        return rank.label(lang)

    def message(self, lang: str = DEFAULT_LANGUAGE, index: int = 0, signed: bool = False) -> str:
        """Message de montée / descente, formulation n° `index`. `signed` : voir PlayerRef.label."""
        return variant(
            lang,
            self.key,
            index,
            name=self.player.cited(signed),
            old=self.label(self.old, lang),
            new=self.label(self.new, lang),
            below=t(lang, f"tier_below_{self.below.lower()}") if self.below else "",
        )

    async def banner(self, lang: str = DEFAULT_LANGUAGE) -> io.BytesIO | None:
        """Bannière image, uniquement pour un changement de tier."""
        if not self.tier_changed:
            return None
        from embeds.rank_banner import build_rank_change_image

        return await build_rank_change_image(self.old, self.new, self.promoted, lang)


def detect_rank_change(
    player: PlayerRef, old: Rank | None, new: Rank, queue_id: int = QUEUE_RANKED_SOLO
) -> RankChange | None:
    if old is None:
        return None
    if rank_value(old.tier, old.division) == rank_value(new.tier, new.division):
        return None
    return RankChange(player, old, new, queue_id)
