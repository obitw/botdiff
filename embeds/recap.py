"""Récap de l'année d'un serveur (/recap) : chiffres et awards, puis rangs de fin de saison."""

from __future__ import annotations

import discord

from i18n import DEFAULT_LANGUAGE, t
from ranks import Rank, short_label
from year_recap import PlayerYear, Recap

from . import draw, images
from .pictures import SeasonRow, Stat, draw_recap, draw_season
from .utils import champion_name

COLOR_RECAP = 0xFFD700
HOUR = 3600


def number(value: int, lang: str) -> str:
    """« 1 240 » / « 1,240 »."""
    return f"{value:,}".replace(",", "\u00a0" if lang == "fr" else ",")


def _hours(seconds: int, lang: str) -> str:
    return f"{number(round(seconds / HOUR), lang)} h"


async def _awards(recap: Recap, lang: str) -> list[tuple[str, str, str]]:
    """(récompense, gagnant, valeur) ; sans candidat, elle est omise."""
    awards = []

    def add(key: str, winner: str, value: str) -> None:
        awards.append((t(lang, key), winner, value))

    if (champion := recap.champion) is not None:
        value = f"×{number(champion.games, lang)} · {champion.wins / champion.games:.0%}"
        add("award_spam", await champion_name(champion.key), value)
    if (player := recap.top("losing_streak")) is not None and player.losing_streak > 1:
        add("recap_streak", player.ref.riot_id, t(lang, "recap_losses", count=player.losing_streak))
    if (duo := recap.cursed_duo) is not None:
        names = " & ".join(ref.riot_id for ref in duo.players)
        add("award_cursed_duo", names, t(lang, "record", wins=duo.wins, losses=duo.losses))
    if (player := recap.top("deaths")) is not None:
        add("award_deaths", player.ref.riot_id, number(player.deaths, lang))
    if (player := recap.top("pentas")) is not None:
        add("recap_most_pentas", player.ref.riot_id, f"×{player.pentas}")
    if (player := recap.top("playtime")) is not None:
        add("recap_most_time", player.ref.riot_id, _hours(player.playtime, lang))
    return awards


def _rank(rank: Rank | None, lang: str) -> str:
    return short_label(rank, lang) if rank else t(lang, "unranked")


def _row(player: PlayerYear, lang: str) -> SeasonRow:
    solo = player.solo
    lp = f" {solo.lp} LP" if solo and solo.lp is not None else ""
    return SeasonRow(
        name=player.ref.riot_id,
        rank=f"{_rank(solo, lang)}{lp}",
        flex=f"Flex {_rank(player.flex, lang)}" if player.flex else "",
        record=t(lang, "recap_record", games=number(player.games, lang), winrate=f"{player.winrate:.0%}"),
        emblem=images.rank_emblem(solo.tier) if solo else None,
        color=draw.TIER_COLORS.get(solo.tier.upper(), draw.WHITE) if solo else draw.MUTED,
    )


async def build_recap_cards(
    recap: Recap, year: int, lang: str = DEFAULT_LANGUAGE, missing: int = 0
) -> tuple[list[discord.Embed], list[discord.File]]:
    """`missing` : joueurs laissés de côté, dont l'historique n'est pas encore récupéré."""
    title, season = t(lang, "recap_title", year=year), t(lang, "recap_ranks_title")
    stats = [
        Stat(t(lang, "recap_games"), number(recap.games, lang)),
        Stat(t(lang, "recap_winrate"), f"{recap.winrate:.0%}"),
        Stat(t(lang, "session_time"), _hours(recap.playtime, lang)),
        Stat(t(lang, "recap_pentas"), str(recap.pentas), draw.AMBER if recap.pentas else draw.WHITE),
    ]
    awards, rows = await _awards(recap, lang), [_row(p, lang) for p in recap.players]
    art = await images.champion_art(recap.champion.key if recap.champion else None)
    text = [" · ".join(f"{s.value} {s.label.lower()}" for s in stats)]
    text += [t(lang, "award_line", label=label, winner=who, value=value) for label, who, value in awards]
    lines = [" · ".join(part for part in (f"**{r.name}**", r.rank, r.flex, r.record) if part) for r in rows]

    embeds, files = [], []
    for name, head, body, render in (
        ("recap", title, text, lambda: draw_recap(title, t(lang, "leaderboard_footer"), stats, awards, art)),
        ("season", season, lines, lambda: draw_season(season, rows)),
    ):
        embed = discord.Embed(title=head, description="\n".join(body)[:4096], color=COLOR_RECAP)
        card, more = await draw.illustrate(embed, name, render)
        embeds.append(card)
        files += more
    if missing:
        embeds[-1].set_footer(text=t(lang, "recap_missing", count=missing))
    return embeds, files
