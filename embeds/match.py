"""Alerte de fin de partie et tableau « Détails des équipes »."""

from __future__ import annotations

import asyncio

import discord

from i18n import DEFAULT_LANGUAGE, VariantPicker, t, variant_key
from leaderboard import is_night
from models import MODE_RANKED, PERF_BAD, PERF_GOOD, Match, PlayerRef
from ranks import LpChange

from . import draw, images, utils
from .cards import TILT_STREAK, build_game_card, is_tilt
from .pictures import Team, TeamRow, draw_teams
from .utils import COLOR_NEUTRAL, TEAM_CONFIG

# (victoire, performance) → phrases dédiées : messages/<langue>/<clé>_<suffixe>.txt
PERFORMANCE_SUFFIXES = {
    (True, PERF_GOOD): "carry",
    (True, PERF_BAD): "carried",
    (False, PERF_GOOD): "unlucky",
    (False, PERF_BAD): "feed",
}


def _message_mode(match: Match, lp: dict[str, LpChange] | None) -> str | None:
    """Mode de la partie pour les phrases. Classée sans LP gagnés ni perdus (placements, nouvelle saison) :
    pas de phrase qui parle de LP."""
    if match.mode == MODE_RANKED and lp is not None and all(change.delta is None for change in lp.values()):
        return None
    return match.mode


def intro_key(match: Match, puuids: list[str], lp: dict[str, LpChange] | None = None) -> str:
    """Clé de la phrase au-dessus de l'alerte, d'après le résultat des joueurs suivis.

    Victoire ou défaite si tous ont le même résultat ; sinon ils étaient adversaires. Remake (affiché
    par /test_alert) : phrases à part. Les phrases propres à un mode (LP en classée, pont en ARAM,
    Arène…) ne sortent que dans ce mode.

    Très bonne ou très mauvaise partie (Match.performance) : phrases dédiées, et elles seules, pour ne
    pas dire « les mates ont bien joué » à qui vient de carry. À plusieurs, il faut que tous aient
    la même performance. Gagner en étant le pire joueur de la partie, c'est s'être fait porter.
    """
    parts = [part for puuid in puuids if (part := match.participant(puuid)) is not None]
    suffix = "_many" if len(parts) > 1 else ""
    if not parts or any(match.is_remake(p) for p in parts):
        return "game_remake"
    if len({p.win for p in parts}) > 1:
        key = "game_versus"
    else:
        key = f"{'game_won' if parts[0].win else 'game_lost'}{suffix}"
        performances = {match.performance(p) for p in parts}
        if len(performances) == 1 and (perf := performances.pop()) is not None:
            return f"{key}_{PERFORMANCE_SUFFIXES[parts[0].win, perf]}"
        if len(parts) == 1 and parts[0].win and match.worst_player() == parts[0]:
            return f"{key}_carried"
    return variant_key(key, _message_mode(match, lp))


def alert_text(
    match: Match,
    players: list[PlayerRef],
    picker: VariantPicker,
    guild_id: int,
    lang: str = DEFAULT_LANGUAGE,
    signed: bool = False,
    streaks: dict[str, int] | None = None,
    lp: dict[str, LpChange] | None = None,
) -> str:
    """Texte au-dessus de l'alerte : phrase sur le résultat, puis le pire joueur de la partie s'il est suivi.

    `signed` : voir PlayerRef.label. `streaks` : à la 4e défaite d'affilée, la phrase de tilt s'ajoute au
    résultat, ou le remplace quand le joueur est seul (elle dit déjà qu'il a perdu). `lp` : voir _message_mode.
    """
    night = "night" if match.ended_at and is_night(match.ended_at) else None
    tilt = variant_key("tilt", _message_mode(match, lp), night)
    tilts = [
        picker.pick(guild_id, lang, tilt, player=p.label(signed), count=TILT_STREAK)
        for p in players
        if is_tilt((streaks or {}).get(p.puuid, 0))
    ]
    if tilts and len(players) == 1:
        text = tilts[0]
    else:
        names = ", ".join(p.cited(signed) for p in players)
        intro = picker.pick(guild_id, lang, intro_key(match, [p.puuid for p in players], lp), names=names)
        text = "\n".join([intro, *tilts])
    worst = match.worst_player()
    # On ne chambre que les joueurs suivis : un inconnu n'intéresse personne sur le serveur.
    tracked = next((p for p in players if worst and p.puuid == worst.puuid), None)
    if tracked is None:
        return text
    line = picker.pick(guild_id, lang, "worst_player")
    # Seul, son pseudo est déjà dans la phrase du dessus ; le KDA et la note sont sur la carte.
    if len(players) > 1:
        line = t(lang, "worst_player_name", name=tracked.cited(signed=True), line=line)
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
