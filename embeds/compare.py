"""/compare : deux joueurs face à face, sur leur rang et leurs dernières parties."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import discord

from i18n import DEFAULT_LANGUAGE, plural, t
from models import Match, PlayerRef
from ranks import Rank

from . import utils
from .utils import COLOR_INFO
from .versus import Duel, Side, build_versus_image, rank_label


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
    champion: str  # le plus joué dans ces parties
    champion_games: int

    @classmethod
    def of(cls, player: PlayerRef, rank: Rank | None, matches: list[Match]) -> Form:
        """`matches` : au moins une partie, toutes jouées par ce joueur."""
        games = [(m, p) for m in matches if (p := m.participant(player.puuid)) is not None]
        parts = [p for _, p in games]
        scores = [s for m, p in games if (s := m.score(p)) is not None]
        n = len(parts)
        champion, champion_games = Counter(p.champion for p in parts).most_common(1)[0]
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
            champion=champion,
            champion_games=champion_games,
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


def _share(a: float, b: float) -> float:
    """Part de la barre à gauche. L'écart est doublé : 7,3 contre 6,7 CS/min doit se voir."""
    total = a + b
    return 0.5 + (a - b) / total if total > 0 else 0.5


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


async def _champion_name(key: str) -> str:
    champions = await utils.get_champions()
    return next((c.name for c in champions.values() if c.key.lower() == key.lower()), key)


async def build_compare_embed(
    left: Form, right: Form, matches: list[Match], lang: str = DEFAULT_LANGUAGE
) -> tuple[discord.Embed, discord.File]:
    """Verdict, puis affiche « VS » avec les stats. `matches` : parties des deux joueurs."""
    duels: list[Duel] = []

    def add(label: str, texts: tuple[str, str], values: tuple[float | None, float | None]) -> None:
        # Une valeur absente perd. Même texte affiché : égalité, même si les valeurs diffèrent un peu.
        a, b = (-1.0 if v is None else v for v in values)
        winner = 0 if texts[0] == texts[1] else (a > b) - (a < b)
        duels.append(Duel(label, *texts, winner, _share(max(a, 0), max(b, 0)) if winner else 0.5))

    def rank_text(form: Form) -> str:
        if form.rank is None:
            return t(lang, "live_unranked")
        return rank_label(form.rank) + (f" · {form.rank.lp} LP" if form.rank.lp is not None else "")

    add(t(lang, "compare_rank"), (rank_text(left), rank_text(right)), (_rank_value(left), _rank_value(right)))
    for key, get, fmt in STATS:
        values = (get(left), get(right))
        texts = tuple("–" if v is None else fmt.format(v) for v in values)
        add(t(lang, key), (texts[0], texts[1]), values)
    points = (sum(d.winner > 0 for d in duels), sum(d.winner < 0 for d in duels))

    async def side(form: Form, score: int) -> Side:
        games = plural(lang, form.champion_games, "game")
        return Side(
            name=form.player.riot_id,
            champion=form.champion,
            caption=f"{await _champion_name(form.champion)} · {games}",
            rank=form.rank,
            points=score,
        )

    sides = (await side(left, points[0]), await side(right, points[1]))
    # Texte de remplacement : ce que montre l'affiche, pour les lecteurs d'écran.
    alt = " VS ".join(f"{s.name} ({s.caption}) {s.points}" for s in sides)
    alt += "".join(f"\n{d.label} : {d.left} / {d.right}" for d in duels)
    file = discord.File(await build_versus_image(*sides, duels), filename="versus.jpg", description=alt)

    lines = [_verdict(left, right, points, lang)]
    wins = head_to_head(left, right, matches)
    if any(wins):
        lines.append(t(lang, "compare_direct", left=wins[0], right=wins[1]))
    # Une seule carte : deux cartes n'ont pas la même largeur dans Discord.
    embed = discord.Embed(
        title=f"⚔️  {left.player.display} vs {right.player.display}",
        description="\n".join(lines),
        color=COLOR_INFO,
    )
    embed.set_image(url="attachment://versus.jpg")
    embed.set_footer(
        text=t(
            lang,
            "compare_footer",
            left=plural(lang, left.games, "game"),
            right=plural(lang, right.games, "game"),
        )
    )
    return embed, file
