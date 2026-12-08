"""Stats d'un joueur sur un champion, comparées aux moyennes de lolalytics à son rang."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import discord

from i18n import DEFAULT_LANGUAGE, plural, t
from lolalytics import ChampionAverages
from models import Participant, PlayerRef

from .utils import COLOR_INFO

# Écart en dessous duquel on considère être dans la moyenne.
EVEN_MARGIN = 0.05


@dataclass(frozen=True)
class PlayerAverages:
    """Moyennes par partie d'un joueur sur un champion (même calcul que lolalytics)."""

    games: int
    kills: float
    deaths: float
    assists: float
    cs: float
    damage: float
    gold: float

    @classmethod
    def of(cls, parts: list[Participant]) -> PlayerAverages:
        n = len(parts)

        def mean(get: Callable[[Participant], int]) -> float:
            return sum(get(p) for p in parts) / n

        return cls(
            games=n,
            kills=mean(lambda p: p.kills),
            deaths=mean(lambda p: p.deaths),
            assists=mean(lambda p: p.assists),
            cs=mean(lambda p: p.cs),
            damage=mean(lambda p: p.damage),
            gold=mean(lambda p: p.gold),
        )

    @property
    def kda(self) -> float:
        # KDA des moyennes, comme celui qu'on calcule à partir de lolalytics.
        return (self.kills + self.assists) / max(self.deaths, 1)


def main_position(parts: list[Participant]) -> str | None:
    positions = Counter(p.position for p in parts if p.position)
    return positions.most_common(1)[0][0] if positions else None


# (clé du libellé, attribut, format, plus c'est haut mieux c'est)
STATS: tuple[tuple[str, str, str, bool], ...] = (
    ("champ_stat_kda", "kda", "{:.2f}", True),
    ("champ_stat_kills", "kills", "{:.1f}", True),
    ("champ_stat_deaths", "deaths", "{:.1f}", False),
    ("champ_stat_assists", "assists", "{:.1f}", True),
    ("champ_stat_cs", "cs", "{:.0f}", True),
    ("champ_stat_damage", "damage", "{:,.0f}", True),
    ("champ_stat_gold", "gold", "{:,.0f}", True),
)


def compare(mine: float, average: float, higher_is_better: bool) -> tuple[str, int]:
    """Pastille (🟢 mieux, 🔴 moins bien, ⚪ dans la moyenne) et écart en pourcentage."""
    if average <= 0:
        return "⚪", 0
    gap = (mine - average) / average
    if abs(gap) < EVEN_MARGIN:
        return "⚪", round(gap * 100)
    better = gap > 0 if higher_is_better else gap < 0
    return ("🟢" if better else "🔴"), round(gap * 100)


def build_champion_embed(
    player: PlayerRef,
    champion: str,
    mine: PlayerAverages,
    reference: ChampionAverages,
    *,
    tier: str | None,
    position: str | None,
    scanned: int,
    queue: str = "ranked",
    lang: str = DEFAULT_LANGUAGE,
) -> discord.Embed:
    tier_label = tier.title() if tier else t(lang, "champ_all_tiers")
    lane_label = t(lang, f"lane_{position}") if position else t(lang, "champ_main_lane")
    reference_line = t(lang, "champ_reference", tier=tier_label, lane=lane_label)
    if reference.games:
        reference_line += t(lang, "champ_sample", games=f"{reference.games:,}")
    lines = [
        reference_line,
        t(
            lang,
            "champ_yours",
            games=plural(lang, mine.games, "game"),
            champion=champion,
            count=scanned,
            queue=t(lang, f"champ_queue_{queue}"),
        ),
        "",
    ]
    better = 0
    for label_key, attr, fmt, higher_is_better in STATS:
        mine_value, average = getattr(mine, attr), getattr(reference, attr)
        icon, gap = compare(mine_value, average, higher_is_better)
        better += icon == "🟢"
        lines.append(
            t(
                lang,
                "champ_line",
                icon=icon,
                stat=t(lang, label_key),
                mine=fmt.format(mine_value),
                average=fmt.format(average),
                gap=f"{gap:+d} %" if lang == "fr" else f"{gap:+d}%",
            )
        )
    lines += ["", t(lang, "champ_summary", better=better, total=len(STATS))]
    embed = discord.Embed(
        title=t(lang, "champ_title", champion=champion, player=player.display),
        description="\n".join(lines),
        color=COLOR_INFO,
    )
    embed.set_footer(text=t(lang, "champ_footer"))
    return embed
