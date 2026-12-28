"""Stats d'un joueur sur un champion, comparées aux moyennes de lolalytics à son rang."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import discord

from i18n import DEFAULT_LANGUAGE, plural, t
from lolalytics import ChampionAverages
from models import Participant, PlayerRef
from ranks import tier_name

from . import draw, images
from .pictures import AverageRow, draw_champion
from .utils import COLOR_INFO, Champion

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


def compare(mine: float, average: float, higher_is_better: bool) -> str:
    """Pastille : 🟢 mieux, 🔴 moins bien, ⚪ dans la moyenne."""
    if average <= 0 or abs(mine - average) / average < EVEN_MARGIN:
        return "⚪"
    return "🟢" if (mine > average) == higher_is_better else "🔴"


async def build_champion_card(
    player: PlayerRef,
    champion: Champion,
    mine: PlayerAverages,
    reference: ChampionAverages,
    *,
    tier: str | None,
    position: str | None,
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[discord.Embed, list[discord.File]]:
    tier_label = tier_name(tier, lang) if tier else t(lang, "champ_all_tiers")
    lane_label = t(lang, f"lane_{position}") if position else t(lang, "champ_main_lane")
    games = plural(lang, mine.games, "game")
    lines = [t(lang, "champ_reference", games=games, tier=tier_label, lane=lane_label)]
    rows = []
    for label_key, attr, fmt, higher_is_better in STATS:
        mine_value, average = getattr(mine, attr), getattr(reference, attr)
        icon = compare(mine_value, average, higher_is_better)
        rows.append(
            AverageRow(
                label=t(lang, label_key),
                mine=fmt.format(mine_value),
                average=fmt.format(average),
                ratio=mine_value / average if average > 0 else 1,
                color={"🟢": draw.WIN, "🔴": draw.LOSS}.get(icon, draw.WHITE),
            )
        )
        lines.append(
            t(
                lang,
                "champ_line",
                icon=icon,
                stat=t(lang, label_key),
                mine=fmt.format(mine_value),
                average=fmt.format(average),
            )
        )
    embed = discord.Embed(
        title=t(lang, "champ_title", champion=champion.name, player=player.display),
        description="\n".join(lines),
        color=COLOR_INFO,
    )
    embed.set_footer(text="lolalytics.com")
    art = await images.champion_art(champion.key)
    average = f"{t(lang, 'champ_average')} {tier_label}" if tier else t(lang, "champ_average")
    # Source des moyennes, sous le nom du champion.
    reference_text = f"{games} · {lane_label} · lolalytics.com"
    return await draw.illustrate(
        embed,
        "champion",
        lambda: draw_champion(champion.name, player.riot_id, reference_text, average, rows, art),
    )
