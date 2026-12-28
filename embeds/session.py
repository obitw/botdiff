"""Embed du récap de session (posté 1 h après la dernière partie d'une session)."""

from __future__ import annotations

import discord

from database import TrackedPlayer
from i18n import VariantPicker, plural, t, variant_key
from models import MODE_RANKED
from sessions import MARATHON_GAMES, Session

from .utils import COLOR_LOSS, COLOR_NEUTRAL, COLOR_WIN, signed_lp


def format_playtime(lang: str, seconds: int) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    if hours == 0:
        return f"{minutes} min"
    return f"{hours} h {minutes:02d}" if lang == "fr" else f"{hours}h{minutes:02d}"


def verdict_text(player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker) -> str:
    """Une seule phrase : l'endurance à partir de MARATHON_GAMES parties, sinon le verdict."""
    mode = MODE_RANKED if session.is_ranked else None
    games = plural(lang, session.count, "game")
    if session.count >= MARATHON_GAMES:
        time = format_playtime(lang, session.playtime)
        key = variant_key("session_marathon", mode)
        return picker.pick(player.guild_id, lang, key, games=games, time=time)
    verdict = session.verdict()
    return picker.pick(
        player.guild_id,
        lang,
        variant_key(verdict.key, mode),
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
