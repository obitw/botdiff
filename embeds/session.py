"""Embed du récap de session (posté 1 h après la dernière partie d'une session)."""

from __future__ import annotations

import discord

from database import TrackedPlayer
from i18n import VariantPicker, plural, t, variant_key
from models import MODE_RANKED
from sessions import MARATHON_GAMES, Session

from .utils import COLOR_LOSS, COLOR_NEUTRAL, COLOR_WIN


def format_playtime(lang: str, seconds: int) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    if hours == 0:
        return f"{minutes} min"
    return f"{hours} h {minutes:02d}" if lang == "fr" else f"{hours}h{minutes:02d}"


def verdict_text(player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker) -> str:
    verdict = session.verdict()
    mode = MODE_RANKED if session.is_ranked else None
    text = picker.pick(
        player.guild_id,
        lang,
        variant_key(verdict.key, mode),
        games=plural(lang, session.count, "game"),
        wins=session.wins,
        losses=session.losses,
        stop=plural(lang, verdict.turning_point, "game"),
        wins_then=verdict.wins_then,
        losses_then=verdict.losses_then,
    )
    if session.count >= MARATHON_GAMES:
        marathon = picker.pick(
            player.guild_id,
            lang,
            variant_key("session_marathon", mode),
            games=plural(lang, session.count, "game"),
            time=format_playtime(lang, session.playtime),
        )
        text = f"{text}\n{marathon}"
    return text


def build_session_embed(
    player: TrackedPlayer, session: Session, lang: str, picker: VariantPicker
) -> discord.Embed:
    color = COLOR_WIN if session.balance > 0 else COLOR_LOSS if session.balance < 0 else COLOR_NEUTRAL
    lines = [
        verdict_text(player, session, lang, picker),
        "",
        t(
            lang,
            "session_record",
            games=plural(lang, session.count, "game"),
            wins=session.wins,
            losses=session.losses,
            winrate=round(100 * session.wins / session.count),
        ),
        session.results,
    ]
    if (lp := session.lp) is not None:
        lines.append(t(lang, "session_lp_up" if lp >= 0 else "session_lp_down", lp=abs(lp)))
    lines.append(t(lang, "session_playtime", time=format_playtime(lang, session.playtime)))
    if (top := session.top_champion()) is not None:
        name, wins, losses = top
        lines.append(t(lang, "session_champion", champion=name, wins=wins, losses=losses))
    return discord.Embed(
        title=t(lang, "session_title", player=player.ref.display),
        description="\n".join(lines),
        color=color,
    )
