"""LP dans /profile : variations, pic et courbe."""

from __future__ import annotations

from datetime import datetime

import discord
from PIL import Image

from goals import rank_label
from i18n import DEFAULT_LANGUAGE, format_day, t
from leaderboard import TIMEZONE
from lp_history import LpHistory, changes, peak
from ranks import rank_from_total

from . import utils
from .lp_chart import draw_lp_chart


def _day(at: int, lang: str) -> str:
    return format_day(lang, datetime.fromtimestamp(at, TIMEZONE).date())


def _delta(value: int) -> str:
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return f"**{sign}{abs(value)} LP**"


def add_lp_field(embed: discord.Embed, history: LpHistory, lang: str = DEFAULT_LANGUAGE) -> None:
    """Variations sur 30 et 7 jours et pic ; file de la courbe en pied de carte."""
    points = history.points
    since = _day(points[0].at, lang)
    parts = []
    for change in changes(points, history.now):
        if change.days is None:
            parts.append(t(lang, "lp_since", date=since, delta=_delta(change.delta)))
        else:
            parts.append(t(lang, "lp_period", days=change.days, delta=_delta(change.delta)))
    top = peak(points)
    best = t(lang, "lp_peak", rank=rank_label(rank_from_total(top.total)), date=_day(top.at, lang))
    # Un seul champ sur toute la largeur : Discord met trois champs « inline » par ligne, et les rangs
    # en occupent déjà deux.
    embed.add_field(name=t(lang, "lp_title"), value="  •  ".join(parts) + f"\n{best}", inline=False)
    embed.set_footer(text=t(lang, "lp_footer", queue=utils.queue_name(history.queue_id, lang), date=since))


def lp_chart(history: LpHistory, lang: str = DEFAULT_LANGUAGE) -> Image.Image:
    points = history.points
    return draw_lp_chart(points, _day(points[0].at, lang), _day(points[-1].at, lang))
