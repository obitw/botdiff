"""/compare : deux joueurs face à face, sur leur rang et leurs dernières parties."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import discord

from i18n import DEFAULT_LANGUAGE, plural, t
from models import Match, PlayerRef
from ranks import Rank

from .utils import COLOR_INFO


@dataclass(frozen=True)
class Form:
    """Rang Solo/Duo et moyennes par partie d'un joueur sur ses dernières parties."""

    player: PlayerRef
    rank: Rank | None
    games: int
    winrate: float
    kda: float
    cs_per_min: float
    damage: float
    vision: float
    score: float | None  # note moyenne (Match.score), None si aucune partie n'est notée

    @classmethod
    def of(cls, player: PlayerRef, rank: Rank | None, matches: list[Match]) -> Form:
        """`matches` : au moins une partie, toutes jouées par ce joueur."""
        games = [(m, p) for m in matches if (p := m.participant(player.puuid)) is not None]
        parts = [p for _, p in games]
        scores = [s for m, p in games if (s := m.score(p)) is not None]
        n = len(parts)
        return cls(
            player=player,
            rank=rank,
            games=n,
            winrate=100 * sum(p.win for p in parts) / n,
            kda=sum(p.kills + p.assists for p in parts) / max(sum(p.deaths for p in parts), 1),
            cs_per_min=sum(p.cs for p in parts) / max(sum(m.duration for m, _ in games) / 60, 1),
            damage=sum(p.damage for p in parts) / n,
            vision=sum(p.vision for p in parts) / n,
            score=sum(scores) / len(scores) if scores else None,
        )


def _rank_value(form: Form) -> float | None:
    return None if form.rank is None else form.rank.total_lp


# (clé du libellé, valeur, format) ; le plus haut gagne partout.
STATS: tuple[tuple[str, Callable[[Form], float | None], str], ...] = (
    ("compare_winrate", lambda f: f.winrate, "{:.0f}%"),
    ("champ_stat_kda", lambda f: f.kda, "{:.2f}"),
    ("compare_cs", lambda f: f.cs_per_min, "{:.1f}"),
    ("champ_stat_damage", lambda f: f.damage, "{:,.0f}"),
    ("compare_vision", lambda f: f.vision, "{:.0f}"),
    ("compare_score", lambda f: f.score, "{:.1f}"),
)


def _line(label: str, left: str, right: str, winner: int, lang: str) -> str:
    """Une stat : la flèche et le gras désignent le meilleur (1 : à gauche, -1 : à droite, 0 : égalité)."""
    icon = {1: "⬅️", -1: "➡️", 0: "➖"}[winner]
    if winner == 1:
        left = f"**{left}**"
    elif winner == -1:
        right = f"**{right}**"
    return t(lang, "compare_line", icon=icon, stat=label, left=left, right=right)


def head_to_head(left: Form, right: Form, matches: list[Match]) -> tuple[int, int]:
    """Victoires de chacun dans les parties où ils étaient l'un contre l'autre."""
    wins = [0, 0]
    for match in {m.match_id: m for m in matches}.values():
        a, b = match.participant(left.player.puuid), match.participant(right.player.puuid)
        if a is not None and b is not None and a.team_id != b.team_id:
            wins[0 if a.win else 1] += 1
    return wins[0], wins[1]


def _verdict(left: Form, right: Form, points: tuple[int, int], lang: str) -> str:
    gap = abs(points[0] - points[1])
    key = "even" if gap == 0 else "close" if gap <= 2 else "clear" if gap <= 5 else "crushing"
    winner, loser = (left, right) if points[0] >= points[1] else (right, left)
    return t(
        lang,
        f"compare_verdict_{key}",
        winner=winner.player.display,
        loser=loser.player.display,
        points=max(points),
        other=min(points),
    )


def build_compare_embed(
    left: Form, right: Form, matches: list[Match], lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """`matches` : parties des deux joueurs, pour leurs face-à-face."""

    def rank_text(form: Form) -> str:
        if form.rank is None:
            return t(lang, "live_unranked")
        return form.rank.label + (f" ({form.rank.lp} LP)" if form.rank.lp is not None else "")

    points = [0, 0]
    lines = []

    def add(label: str, texts: tuple[str, str], values: tuple[float | None, float | None]) -> None:
        # Même texte affiché : égalité, même si les valeurs diffèrent un peu. Une valeur absente perd.
        a, b = (-1.0 if v is None else v for v in values)
        winner = 0 if texts[0] == texts[1] else (a > b) - (a < b)
        if winner:
            points[0 if winner > 0 else 1] += 1
        lines.append(_line(label, *texts, winner, lang))

    add(t(lang, "compare_rank"), (rank_text(left), rank_text(right)), (_rank_value(left), _rank_value(right)))
    for key, get, fmt in STATS:
        values = (get(left), get(right))
        texts = tuple("–" if v is None else fmt.format(v) for v in values)
        add(t(lang, key), (texts[0], texts[1]), values)

    wins = head_to_head(left, right, matches)
    if any(wins):
        lines += ["", t(lang, "compare_direct", left=wins[0], right=wins[1])]
    lines += ["", _verdict(left, right, (points[0], points[1]), lang)]

    embed = discord.Embed(
        title=f"⚔️  {left.player.display} vs {right.player.display}",
        description="\n".join(lines),
        color=COLOR_INFO,
    )
    embed.set_footer(
        text=t(
            lang,
            "compare_footer",
            left=plural(lang, left.games, "game"),
            right=plural(lang, right.games, "game"),
        )
    )
    return embed
