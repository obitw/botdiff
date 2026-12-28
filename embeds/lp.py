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

from .lp_chart import draw_lp_chart
from .pictures import Stat, signed_color
from .utils import signed_lp


def _day(at: int, lang: str) -> str:
    return format_day(lang, datetime.fromtimestamp(at, TIMEZONE).date())


def _delta(value: int) -> str:
    return f"**{signed_lp(value)}**"


def add_lp_field(embed: discord.Embed, history: LpHistory, lang: str = DEFAULT_LANGUAGE) -> None:
    """Variations sur 30 et 7 jours et pic. Rien si le bot n'a pas encore enregistré de variation."""
    points = history.recorded
    if len(points) < 2:
        return
    since = _day(points[0].at, lang)
    parts = []
    for change in changes(points, history.now):
        if change.days is None:
            parts.append(t(lang, "lp_since", date=since, delta=_delta(change.delta)))
        else:
            parts.append(t(lang, "lp_period", days=change.days, delta=_delta(change.delta)))
    top = peak(points)
    best = t(lang, "lp_peak", rank=rank_label(rank_from_total(top.total), lang), date=_day(top.at, lang))
    # Un seul champ sur toute la largeur : Discord met trois champs « inline » par ligne, et les rangs
    # en occupent déjà deux.
    embed.add_field(name=t(lang, "lp_title"), value=" · ".join([*parts, best]), inline=False)


def lp_stats(history: LpHistory, lang: str = DEFAULT_LANGUAGE) -> list[Stat]:
    """Variations et pic, pour la carte de /profile."""
    points = history.recorded
    if len(points) < 2:
        return []
    stats = []
    for change in changes(points, history.now):
        if change.days is None:
            label = t(lang, "lp_since", date=_day(points[0].at, lang), delta="")
        else:
            label = t(lang, "lp_period", days=change.days, delta="")
        stats.append(Stat(label.rstrip(" :"), signed_lp(change.delta), signed_color(change.delta)))
    top = peak(points)
    stats.append(Stat(t(lang, "lp_peak_label"), rank_label(rank_from_total(top.total), lang)))
    return stats


def lp_chart(history: LpHistory, lang: str = DEFAULT_LANGUAGE) -> Image.Image:
    points = history.points
    note = t(lang, "lp_estimated") if points[0].estimated else ""
    return draw_lp_chart(points, _day(points[0].at, lang), _day(points[-1].at, lang), note)
