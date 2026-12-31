"""Embed du récap de session (posté 2 h après la dernière partie d'une session)."""

from __future__ import annotations

import discord

from database import TrackedPlayer
from i18n import VariantPicker, plural, t, variant_key
from leaderboard import is_night
from models import MODE_RANKED
from sessions import MARATHON_GAMES, Session

from . import draw, images
from .pictures import Stat, draw_session, signed_color
from .utils import COLOR_LOSS, COLOR_NEUTRAL, COLOR_WIN, champion_name, signed_lp


def format_playtime(lang: str, seconds: int) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    if hours == 0:
        return f"{minutes} min"
    return f"{hours} h {minutes:02d}" if lang == "fr" else f"{hours}h{minutes:02d}"


# Verdicts dont les phrases de classée parlent de LP gagnés (1) ou perdus (-1).
LP_SIGNS = {
    "session_one_win": 1, "session_flawless": 1, "session_good": 1, "session_comeback": 1,
    "session_one_loss": -1, "session_disaster": -1, "session_bad": -1,
}  # fmt: skip


def _mode(session: Session, key: str) -> str | None:
    """Phrases de classée : seulement si les LP sont connus (pas en placements) et vont dans le sens du bilan.

    Trois victoires et deux défaites peuvent faire perdre des LP : « on prend les LP » serait faux.
    """
    if not session.is_ranked or session.lp is None:
        return None
    return MODE_RANKED if session.lp * LP_SIGNS.get(key, 0) > 0 or key not in LP_SIGNS else None


def verdict_text(player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker) -> str:
    """Une seule phrase : l'endurance à partir de MARATHON_GAMES parties, sinon le verdict."""
    night = "night" if is_night(session.ended_at) else None
    games = plural(lang, session.count, "game")
    if session.count >= MARATHON_GAMES:
        time = format_playtime(lang, session.playtime)
        key = variant_key("session_marathon", _mode(session, "session_marathon"), night)
        return picker.pick(player.guild_id, lang, key, games=games, time=time)
    verdict = session.verdict()
    return picker.pick(
        player.guild_id,
        lang,
        variant_key(verdict.key, _mode(session, verdict.key), night),
        games=games,
        wins=session.wins,
        losses=session.losses,
        stop=plural(lang, verdict.turning_point, "game"),
        wins_then=verdict.wins_then,
        losses_then=verdict.losses_then,
    )


def build_session_embed(
    player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker
) -> discord.Embed:
    color = COLOR_WIN if session.balance > 0 else COLOR_LOSS if session.balance < 0 else COLOR_NEUTRAL
    details = []
    if (lp := session.lp) is not None:
        details.append(f"**{signed_lp(lp)}**")
    details.append(format_playtime(lang, session.playtime))
    if (top := session.top_champion()) is not None:
        details.append(top[0])
    return discord.Embed(
        title=t(lang, "session_title", player=player.ref.display),
        description="\n".join(
            [verdict_text(player, session, lang, picker), session.results, " · ".join(details)]
        ),
        color=color,
    )


async def build_session_card(
    player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker, signed: bool = False
) -> tuple[discord.Embed, list[discord.File]]:
    """La phrase du verdict, et l'image : chaque partie dans l'ordre, LP, bilan et durée.

    `signed` : envoyé au nom du joueur, l'image ne répète pas son pseudo.
    """
    embed = build_session_embed(player, session, lang, picker)
    assert embed.description is not None
    verdict = embed.description.split("\n")[0]
    top = session.top_champion()
    icons = await images.champion_icons(g.champion for g in session.games)
    art = await images.champion_art(top[0] if top else None)
    stats = []
    if (lp := session.lp) is not None:
        stats.append(Stat("LP", signed_lp(lp).removesuffix(" LP"), signed_color(lp)))
    stats += [
        Stat(t(lang, "session_record"), t(lang, "record", wins=session.wins, losses=session.losses)),
        Stat(t(lang, "session_time"), format_playtime(lang, session.playtime)),
    ]
    if top is not None:
        stats.append(Stat(t(lang, "session_champion"), await champion_name(top[0])))
    games = [(g.win, icons[g.champion]) for g in session.games]
    color = signed_color(session.balance)
    name = "" if signed else player.riot_id
    return await draw.illustrate(
        embed,
        "session",
        lambda: draw_session(t(lang, "session_label"), name, color, stats, games, art),
        verdict,
    )
