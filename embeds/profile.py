"""Profil d'un joueur : rangs, moyennes sur les dernières parties, champions joués."""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

import discord
from PIL import Image

from i18n import DEFAULT_LANGUAGE, t
from lp_history import LpHistory
from models import Match, PlayerRef
from ranks import Rank, short_label

from . import draw, images, utils
from .lp import add_lp_field, lp_chart, lp_stats
from .pictures import QueueBlock, Stat, draw_profile
from .utils import DDRAGON_PROFILE_ICON, RANK_COLORS, dpm_url

TOP_CHAMPIONS = 3


def _format_queue_entry(entry: dict[str, Any], lang: str) -> tuple[str, str]:
    """(« Gold I · 12 LP », « 48V 39D · 55% »)."""
    wins, losses = entry["wins"], entry["losses"]
    winrate = wins / (wins + losses) * 100 if wins + losses else 0
    return (
        f"{short_label(Rank(entry['tier'], entry['rank']), lang)} · {entry['leaguePoints']} LP",
        f"{t(lang, 'record', wins=wins, losses=losses)} · {winrate:.0f}%",
    )


def _averages(puuid: str, matches: list[Match], lang: str) -> tuple[list[Stat], Counter[str], int]:
    """Moyennes par partie, champions joués et nombre de parties."""
    games = [(m, p) for m in matches if (p := m.participant(puuid)) is not None]
    champions = Counter(p.champion for _, p in games)
    if not games:
        return [], champions, 0
    n = len(games)
    kills, deaths, assists = (sum(getattr(p, k) for _, p in games) for k in ("kills", "deaths", "assists"))
    minutes = sum(m.duration for m, _ in games) / 60
    cs_per_min = sum(p.cs for _, p in games) / minutes if minutes else 0
    damage = sum(p.damage for _, p in games) / n
    stats = [
        Stat(t(lang, "profile_averages", count=n), f"{kills / n:.1f} / {deaths / n:.1f} / {assists / n:.1f}"),
        Stat(t(lang, "champ_stat_kda"), f"{(kills + assists) / max(deaths, 1):.2f}"),
        Stat("CS/min", f"{cs_per_min:.1f}"),
        Stat(t(lang, "champ_stat_damage"), f"{int(damage):,}"),
    ]
    return stats, champions, n


async def build_profile_embed(
    player: PlayerRef,
    summoner: dict[str, Any],
    league_entries: list[dict[str, Any]],
    matches: list[Match],
    lang: str = DEFAULT_LANGUAGE,
    lp: LpHistory | None = None,
) -> tuple[discord.Embed, list[discord.File], discord.ui.View]:
    entries = {entry["queueType"]: entry for entry in league_entries}
    stats, champions, count = _averages(player.puuid, matches, lang)
    top = champions.most_common(TOP_CHAMPIONS)
    level = t(lang, "profile_level", level=summoner["summonerLevel"])

    # Version texte, envoyée si l'image ne peut pas être dessinée.
    best_tier = "UNRANKED"
    queues = []
    embed = discord.Embed()
    embed.set_author(name=f"{player.display} · {level}")
    for name, queue_type in (("Solo/Duo", "RANKED_SOLO_5x5"), ("Flex", "RANKED_FLEX_SR")):
        entry = entries.get(queue_type)
        rank, detail = _format_queue_entry(entry, lang) if entry else (t(lang, "unranked"), "")
        if entry and best_tier == "UNRANKED":
            best_tier = entry["tier"].upper()
        embed.add_field(name=name, value=f"**{rank}**\n{detail}".rstrip(), inline=True)
        queues.append(QueueBlock(name, rank, detail, images.rank_emblem(entry["tier"]) if entry else None))
    embed.color = discord.Color(RANK_COLORS.get(best_tier, RANK_COLORS["UNRANKED"]))
    if lp is not None:
        add_lp_field(embed, lp, lang)
    if count:
        kda, *others = stats
        text = " · ".join([f"**{kda.value}**", *(f"{s.label} {s.value}" for s in others)])
        embed.add_field(name=kda.label, value=text, inline=False)
        names = ", ".join([f"{await utils.champion_name(c)} ({n})" for c, n in top])
        embed.set_footer(text=t(lang, "profile_champions", champions=names))
    else:
        embed.add_field(name="\u200b", value=t(lang, "profile_no_games"), inline=False)

    version = await utils.get_ddragon_version()
    icon, art, icons = await asyncio.gather(
        images.download_image(
            DDRAGON_PROFILE_ICON.format(version=version, icon_id=summoner["profileIconId"])
        ),
        images.champion_art(top[0][0] if top else None),
        images.champion_icons(c for c, _ in top),
    )

    def render() -> Image.Image:
        chart = (t(lang, "lp_title"), lp_stats(lp, lang), lp_chart(lp, lang)) if lp else None
        color = draw.TIER_COLORS.get(best_tier, draw.BLUE)
        played = [(icons[c], n) for c, n in top]
        return draw_profile(player.riot_id, level, icon, color, queues, stats, played, art, chart)

    card, files = await draw.illustrate(embed, "profile", render)
    view = discord.ui.View()
    view.add_item(
        discord.ui.Button(
            label="DPM.LOL", url=dpm_url(player.riot_id, player.tag), style=discord.ButtonStyle.link
        )
    )
    return card, files, view
