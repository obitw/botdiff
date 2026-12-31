"""Embeds du classement hebdomadaire et des awards de la semaine."""

from __future__ import annotations

import io
from collections import Counter

import discord
from PIL import Image

from database import PlayedGame, PlayerResults
from i18n import DEFAULT_LANGUAGE, format_day, t
from leaderboard import Award, Week, compute_awards, rank_by_games, rank_by_wins

from . import draw, images
from .highlights import animate_podium
from .pictures import PodiumRow, draw_awards, draw_leaderboard
from .utils import COLOR_INFO

COLOR_AWARDS = 0xFFD700

MAX_LINES = 3  # podium seulement
MEDALS = ("🥇", "🥈", "🥉")


def format_week(week: Week, lang: str = DEFAULT_LANGUAGE) -> str:
    """« Semaine du 30 novembre au 6 décembre 2026 » / « Week of Nov 30 – Dec 6, 2026 »."""
    end = format_day(lang, week.sunday)
    end += f", {week.sunday.year}" if lang == "en" else f" {week.sunday.year}"
    return t(lang, "week", start=format_day(lang, week.monday), end=end)


def _place(index: int) -> str:
    return MEDALS[index] if index < len(MEDALS) else f"`{index + 1}.`"


def _games_line(i: int, r: PlayerResults, lang: str) -> str:
    return t(
        lang,
        "games_line",
        place=_place(i),
        player=r.ref.display,
        games=r.games,
        wins=r.wins,
        losses=r.losses,
    )


def _wins_line(i: int, r: PlayerResults, lang: str) -> str:
    return t(
        lang,
        "wins_line",
        place=_place(i),
        player=r.ref.display,
        wins=r.wins,
        winrate=r.winrate,
    )


def build_leaderboard_embed(
    results: list[PlayerResults], week: Week, title: str, lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    embed = discord.Embed(title=title, description=format_week(week, lang), color=COLOR_INFO)
    if not results:
        embed.description += "\n\n" + t(lang, "leaderboard_empty")
    else:
        by_games = rank_by_games(results)[:MAX_LINES]
        by_wins = rank_by_wins(results)[:MAX_LINES]
        embed.add_field(
            name=t(lang, "most_games"),
            value="\n".join(_games_line(i, r, lang) for i, r in enumerate(by_games)),
            inline=False,
        )
        embed.add_field(
            name=t(lang, "most_wins"),
            value="\n".join(_wins_line(i, r, lang) for i, r in enumerate(by_wins)) or t(lang, "no_wins"),
            inline=False,
        )
    embed.set_footer(text=t(lang, "leaderboard_footer"))
    return embed


def build_awards_embed(awards: list[Award], lang: str = DEFAULT_LANGUAGE) -> discord.Embed:
    lines = [t(lang, "award_line", label=a.label, winner=a.winner, value=a.value) for a in awards]
    return discord.Embed(title=t(lang, "awards_title"), description="\n".join(lines), color=COLOR_AWARDS)


async def build_week_cards(
    results: list[PlayerResults],
    games: list[PlayedGame],
    week: Week,
    title: str,
    lang: str = DEFAULT_LANGUAGE,
    animated: bool = False,
) -> tuple[list[discord.Embed], list[discord.File]]:
    """Classement de la semaine, suivi des awards s'il y en a. `animated` : le podium se dévoile place par place."""

    def record(r: PlayerResults) -> str:
        return t(lang, "record", wins=r.wins, losses=r.losses)

    by_games, by_wins = rank_by_games(results)[:MAX_LINES], rank_by_wins(results)[:MAX_LINES]
    podiums = [
        (t(lang, "most_games"), [PodiumRow(r.ref.riot_id, str(r.games), record(r)) for r in by_games]),
        (t(lang, "most_wins"), [PodiumRow(r.ref.riot_id, str(r.wins), f"{r.winrate:.0%}") for r in by_wins]),
    ]
    # En fond, le champion le plus joué de la semaine par le premier.
    leader = by_games[0].puuid if by_games else None
    champions = Counter(g.champion for g in games if g.puuid == leader and g.champion)
    art = await images.champion_art(champions.most_common(1)[0][0] if champions else None)
    embed = build_leaderboard_embed(results, week, title, lang)
    empty = t(lang, "leaderboard_empty" if not results else "no_wins")

    def render(shown: list[tuple[str, list[PodiumRow]]]) -> Image.Image:
        return draw_leaderboard(title, format_week(week, lang), shown, empty if shown is podiums else "", art)

    def reveal(card: Image.Image) -> io.BytesIO:
        bare = render([(label, []) for label, _ in podiums])
        draw.paint_edge(bare, discord.Color(COLOR_INFO).to_rgb())
        return animate_podium(card, bare, [len(rows) for _, rows in podiums])

    animate = reveal if animated and results else None
    card, files = await draw.illustrate(embed, "leaderboard", lambda: render(podiums), None, animate)
    embeds = [card]
    if awards := compute_awards(games, lang):
        rows = [(a.label, _short(a.winner), a.value) for a in awards]
        card, more = await draw.illustrate(
            build_awards_embed(awards, lang), "awards", lambda: draw_awards(t(lang, "awards_title"), rows)
        )
        embeds.append(card)
        files += more
    return embeds, files


def _short(winner: str) -> str:
    """Pseudos sans tag, pour tenir dans la case (« Alice & Bob »)."""
    return " & ".join(name.rpartition("#")[0] for name in winner.split(" & "))
