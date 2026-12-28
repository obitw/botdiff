"""Alerte de fin de partie et tableau « Détails des équipes »."""

from __future__ import annotations

import asyncio

import discord

from i18n import DEFAULT_LANGUAGE, VariantPicker, recall, t, variant_key
from models import PERF_BAD, PERF_GOOD, Match, PlayerRef
from ranks import LpChange

from . import draw, images, utils
from .cards import build_game_card, format_score
from .pictures import Team, TeamRow, draw_teams
from .utils import COLOR_NEUTRAL, TEAM_CONFIG

# (victoire, performance) → phrases dédiées : messages/<langue>/<clé>_<suffixe>.txt
PERFORMANCE_SUFFIXES = {
    (True, PERF_GOOD): "carry",
    (True, PERF_BAD): "carried",
    (False, PERF_GOOD): "unlucky",
    (False, PERF_BAD): "feed",
}


def intro_key(match: Match, puuids: list[str]) -> str:
    """Clé de la phrase au-dessus de l'alerte, d'après le résultat des joueurs suivis.

    Victoire ou défaite si tous ont le même résultat ; phrase neutre sinon (joueurs dans
    des équipes opposées, ou remake affiché par /test_alert). Les phrases propres à un mode
    (LP en classée, pont en ARAM, Arène…) ne sortent que dans ce mode.

    Très bonne ou très mauvaise partie (Match.performance) : phrases dédiées, et elles seules, pour ne
    pas dire « les mates ont bien joué » à qui vient de carry. À plusieurs, il faut que tous aient
    la même performance.
    """
    parts = [part for puuid in puuids if (part := match.participant(puuid)) is not None]
    suffix = "_many" if len(parts) > 1 else ""
    if not parts or any(match.is_remake(p) for p in parts) or len({p.win for p in parts}) > 1:
        key = f"game_finished{suffix}"
    else:
        key = f"{'game_won' if parts[0].win else 'game_lost'}{suffix}"
        performances = {match.performance(p) for p in parts}
        if len(performances) == 1 and (perf := performances.pop()) is not None:
            return f"{key}_{PERFORMANCE_SUFFIXES[parts[0].win, perf]}"
    return variant_key(key, match.mode)


def alert_text(
    match: Match,
    players: list[PlayerRef],
    picker: VariantPicker,
    guild_id: int,
    lang: str = DEFAULT_LANGUAGE,
    start_text: str = "",
) -> str:
    """Texte au-dessus de l'alerte : phrase sur le résultat, puis en petit le rappel de l'alerte de début
    (`start_text`) et le pire joueur de la partie s'il est suivi."""
    names = ", ".join(f"**{p.display}**" for p in players)
    text = picker.pick(guild_id, lang, intro_key(match, [p.puuid for p in players]), names=names)
    parts = [part for p in players if (part := match.participant(p.puuid)) is not None]
    if len({part.win for part in parts}) == 1:  # équipes opposées : ni victoire ni défaite
        line = recall(lang, start_text, parts[0].win, sum(part.deaths for part in parts))
        text += f"\n-# {line}" if line else ""
    worst = match.worst_player()
    score = match.score(worst) if worst else None
    # On ne chambre que les joueurs suivis : un inconnu n'intéresse personne sur le serveur.
    tracked = next((p for p in players if worst and p.puuid == worst.puuid), None)
    if worst is None or score is None or tracked is None:
        return text
    line = picker.pick(
        guild_id,
        lang,
        "worst_player",
        name=f"**{tracked.display}** ({worst.champion})",
        kda=f"{worst.kills}/{worst.deaths}/{worst.assists}",
        score=format_score(score, lang),
    )
    return f"{text}\n-# {line}"


async def build_match_embed(
    match: Match,
    players: list[PlayerRef],
    streaks: dict[str, int] | None = None,
    lp: dict[str, LpChange] | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[list[discord.Embed], list[discord.File], discord.ui.View]:
    """Une carte par joueur suivi présent dans la partie, plus les boutons."""
    from .views import MatchDetailsView

    streaks = streaks or {}
    lp = lp or {}
    present = [(pl, match.participant(pl.puuid)) for pl in players]
    present = [(pl, part) for pl, part in present if part is not None]

    cards = await asyncio.gather(
        *(
            build_game_card(
                match,
                part,
                f"match_{i}",
                player=pl.riot_id if len(present) > 1 else "",
                streak=streaks.get(pl.puuid, 0),
                lp=lp.get(pl.puuid),
                lang=lang,
            )
            for i, (pl, part) in enumerate(present)
        )
    )
    embeds = [embed for embed, _ in cards]
    files = [file for _, card_files in cards for file in card_files]
    return embeds, files, MatchDetailsView(match.match_id, players, lang)


def _format_damage(damage: int) -> str:
    if damage < 1000:
        return str(damage)
    return f"{damage / 1000:.1f}k".replace(".0k", "k")


def build_team_details_embed(
    match: Match, tracked_puuids: set[str], lang: str = DEFAULT_LANGUAGE
) -> discord.Embed:
    """Tableau KDA / dégâts des 10 joueurs, en texte ; les joueurs suivis sont en gras."""
    max_damage = max((p.damage for p in match.participants), default=0)
    lines = ["◽ `CHAMP   ` `   KDA   ` `  DMG  `"]

    for idx, team_id in enumerate(sorted({p.team_id for p in match.participants})):
        if idx > 0:
            lines.append("")
        conf = TEAM_CONFIG.get(team_id, TEAM_CONFIG[0])
        for p in (p for p in match.participants if p.team_id == team_id):
            filled = round(p.damage / max_damage * 4) if max_damage else 0
            bar = conf["bar"] * filled + "⬛" * (4 - filled)
            champ = f"`{p.champion[:8]:<8}`"
            kda = f"`{f'{p.kills}/{p.deaths}/{p.assists}':^9}`"
            dmg = f"`{_format_damage(p.damage):>5}`"
            if p.puuid in tracked_puuids:
                champ, kda, dmg = f"**{champ}**", f"**{kda}**", f"**{dmg}**"
            lines.append(f"{conf['icon']} {champ} {kda} {bar} {dmg}")

    return discord.Embed(title=t(lang, "team_details"), color=COLOR_NEUTRAL, description="\n".join(lines))


async def build_team_details_card(
    match: Match, tracked: dict[str, str], lang: str = DEFAULT_LANGUAGE
) -> tuple[discord.Embed, list[discord.File]]:
    """Les deux équipes, joueur par joueur. `tracked` : PUUID → pseudo des joueurs suivis."""
    icons = await images.champion_icons(p.champion for p in match.participants)
    names = {p.champion: await utils.champion_name(p.champion) for p in match.participants}
    teams = []
    for team_id in sorted({p.team_id for p in match.participants}):
        members = [p for p in match.participants if p.team_id == team_id]
        rows = [
            TeamRow(
                champion=names[p.champion],
                icon=icons[p.champion],
                player=tracked.get(p.puuid, ""),
                kda=f"{p.kills} / {p.deaths} / {p.assists}",
                damage=p.damage,
                damage_text=_format_damage(p.damage),
            )
            for p in members
        ]
        title = t(lang, "victory" if members[0].win else "defeat")
        color = {100: draw.BLUE, 200: draw.RED}.get(team_id, draw.MUTED)
        teams.append(Team(title, color, sum(p.kills for p in members), rows))
    context = f"{t(lang, 'champ_stat_damage')} · {utils.format_duration(match.duration)}"
    embed = build_team_details_embed(match, set(tracked), lang)
    return await draw.illustrate(embed, "details", lambda: draw_teams(teams, context))
