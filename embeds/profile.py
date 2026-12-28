"""Profil d'un joueur : rangs, moyennes sur les dernières parties, champions joués."""

from __future__ import annotations

import io
from collections import Counter
from typing import Any

import discord

from i18n import DEFAULT_LANGUAGE, t
from lp_history import LpHistory
from models import Match, PlayerRef

from . import images, utils
from .lp import add_lp_field, lp_chart
from .utils import CD_RANK_ICON, DDRAGON_PROFILE_ICON, RANK_COLORS, dpm_url

TOP_CHAMPIONS = 3


def _format_queue_entry(entry: dict[str, Any], lang: str) -> str:
    wins, losses = entry["wins"], entry["losses"]
    winrate = wins / (wins + losses) * 100 if wins + losses else 0
    return (
        f"**{entry['tier'].title()} {entry['rank']}** · {entry['leaguePoints']} LP\n"
        f"{t(lang, 'record', wins=wins, losses=losses)} · {winrate:.0f}%"
    )


def _averages(puuid: str, matches: list[Match], lang: str) -> tuple[int, str, Counter[str]]:
    games = [(m, m.participant(puuid)) for m in matches]
    games = [(m, p) for m, p in games if p is not None]
    champions = Counter(p.champion for _, p in games)
    if not games:
        return 0, t(lang, "profile_no_games"), champions

    n = len(games)
    kills = sum(p.kills for _, p in games)
    deaths = sum(p.deaths for _, p in games)
    assists = sum(p.assists for _, p in games)
    minutes = sum(m.duration for m, _ in games) / 60
    cs_per_min = sum(p.cs for _, p in games) / minutes if minutes else 0
    damage = sum(p.damage for _, p in games) / n
    text = (
        f"**{kills / n:.1f} / {deaths / n:.1f} / {assists / n:.1f}**"
        f" ({(kills + assists) / max(deaths, 1):.2f}) · {cs_per_min:.1f} CS/min"
        f" · {t(lang, 'damage', damage=f'{int(damage):,}')}"
    )
    return n, text, champions


async def build_profile_embed(
    player: PlayerRef,
    summoner: dict[str, Any],
    league_entries: list[dict[str, Any]],
    matches: list[Match],
    lang: str = DEFAULT_LANGUAGE,
    lp: LpHistory | None = None,
) -> tuple[discord.Embed, list[discord.File], discord.ui.View]:
    solo = flex = t(lang, "unranked")
    best_tier = "UNRANKED"
    for entry in league_entries:
        if entry["queueType"] == "RANKED_SOLO_5x5":
            solo = _format_queue_entry(entry, lang)
            best_tier = entry["tier"]
        elif entry["queueType"] == "RANKED_FLEX_SR":
            flex = _format_queue_entry(entry, lang)
            if best_tier == "UNRANKED":
                best_tier = entry["tier"]

    count, averages, champions = _averages(player.puuid, matches, lang)
    top = champions.most_common(TOP_CHAMPIONS)

    embed = discord.Embed(color=RANK_COLORS.get(best_tier, RANK_COLORS["UNRANKED"]))
    version = await utils.get_ddragon_version()
    embed.set_author(
        name=f"{player.display} · {t(lang, 'profile_level', level=summoner['summonerLevel'])}",
        icon_url=DDRAGON_PROFILE_ICON.format(version=version, icon_id=summoner["profileIconId"]),
    )
    embed.add_field(name="Solo/Duo", value=solo, inline=True)
    embed.add_field(name="Flex", value=flex, inline=True)
    if lp is not None:
        add_lp_field(embed, lp, lang)
    embed.add_field(name=t(lang, "profile_averages", count=count), value=averages, inline=False)

    files = []
    if best_tier != "UNRANKED":
        emblem = await images.download_image(CD_RANK_ICON.format(tier=best_tier.lower()))
        if emblem is not None:
            bbox = emblem.getbbox()
            if bbox:
                emblem = emblem.crop(bbox)
            buf = io.BytesIO()
            emblem.save(buf, format="PNG")
            buf.seek(0)
            files.append(discord.File(buf, filename="rank.png"))
            embed.set_thumbnail(url="attachment://rank.png")

    strip = await images.build_champions_strip([c for c, _ in top])
    # Les icônes suffisent ; les noms restent dans le texte de remplacement de l'image.
    alt = t(lang, "profile_champions", champions=", ".join(f"{c} ({n})" for c, n in top)) if top else None
    if lp is not None:
        # Une seule image par carte : les champions au-dessus de la courbe.
        chart = images.stack_over_chart(strip, lp_chart(lp, lang))
        files.append(discord.File(images.to_png(chart), filename="lp.png", description=alt))
        embed.set_image(url="attachment://lp.png")
    elif strip is not None:
        files.append(discord.File(images.to_png(strip), filename="champs.png", description=alt))
        embed.set_image(url="attachment://champs.png")

    view = discord.ui.View()
    view.add_item(
        discord.ui.Button(
            label="DPM.LOL", url=dpm_url(player.riot_id, player.tag), style=discord.ButtonStyle.link
        )
    )
    return embed, files, view
