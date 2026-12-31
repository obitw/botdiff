"""Embeds des objectifs de rang : /goals, /goal show et le point quotidien."""

from __future__ import annotations

from datetime import datetime

import discord

from database import TrackedPlayer
from goals import (
    DEADLINE_WARNING_DAYS,
    INACTIVE_DAYS,
    GoalStatus,
    Progress,
    State,
    rank_label,
    target_label,
)
from i18n import VariantPicker, format_day, plural, t
from leaderboard import TIMEZONE

from . import draw, images
from .pictures import GoalRow, draw_goals
from .utils import COLOR_INFO

BAR_LENGTH = 10
MAX_ENTRIES = 15  # limite de taille d'un embed Discord


def progress_bar(percent: float) -> str:
    filled = round(min(max(percent, 0.0), 1.0) * BAR_LENGTH)
    return f"`{'▓' * filled}{'░' * (BAR_LENGTH - filled)}`"


def _target(progress: Progress, lang: str) -> str:
    return target_label(progress.goal.target_tier, progress.goal.target_division, lang)


def _state_message(progress: Progress, lang: str, picker: VariantPicker) -> str:
    goal, target = progress.goal, _target(progress, lang)
    if goal.status == GoalStatus.FAILED:
        key = "goal_state_failed"
        return picker.pick(progress.goal.guild_id, lang, key, target=target)
    if goal.status == GoalStatus.ACHIEVED or progress.state is State.REACHED:
        message = t(lang, "goal_state_reached")
        if goal.achieved_at:
            day = datetime.fromtimestamp(goal.achieved_at, TIMEZONE).date()
            message += f" ({t(lang, 'goal_achieved_on', date=format_day(lang, day))})"
        return message
    if progress.state is State.UNRANKED:
        key = "goal_state_unranked"
        return picker.pick(progress.goal.guild_id, lang, key)
    if progress.state is State.BELOW_START:
        assert progress.current is not None
        key = "goal_state_below_start"
        return picker.pick(
            progress.goal.guild_id, lang, key, target=target, current=rank_label(progress.current, lang)
        )
    wins = plural(lang, progress.wins_needed, "goal_win")
    if progress.state is State.CLOSE:
        key = "goal_state_close"
        return picker.pick(progress.goal.guild_id, lang, key, remaining=progress.remaining_lp, wins=wins)
    if progress.days_left is not None and progress.days_left <= DEADLINE_WARNING_DAYS:
        key = "goal_state_rush"
        days = plural(lang, max(progress.days_left, 1), "goal_day")
        return picker.pick(progress.goal.guild_id, lang, key, wins=wins, days=days)
    key = "goal_state_on_track" if progress.state is State.ON_TRACK else "goal_state_far"
    return picker.pick(progress.goal.guild_id, lang, key, wins=wins)


def _details(progress: Progress, lang: str, daily: bool) -> list[str]:
    """Variation du jour et date limite."""
    details = []
    if daily and progress.daily_delta is not None:
        delta = progress.daily_delta
        if delta > 0:
            details.append(t(lang, "goal_delta_up", lp=delta))
        elif delta < 0:
            details.append(t(lang, "goal_delta_down", lp=-delta))
        else:
            details.append(t(lang, "goal_delta_none"))
    days_left, deadline = progress.days_left, progress.goal.deadline
    if progress.goal.status == GoalStatus.ACTIVE and deadline is not None and days_left is not None:
        if days_left <= 0:
            details.append(t(lang, "goal_deadline_today"))
        elif days_left <= DEADLINE_WARNING_DAYS:
            details.append(t(lang, "goal_deadline_soon", days=days_left))
        else:
            details.append(t(lang, "goal_deadline_date", date=format_day(lang, deadline)))
    return details


def goal_entry(
    player: TrackedPlayer,
    progress: Progress,
    lang: str,
    daily: bool = False,
    picker: VariantPicker | None = None,
    comment: bool = True,
) -> str:
    picker = picker or VariantPicker()
    current = rank_label(progress.current, lang) if progress.current else t(lang, "unranked")
    lines = [f"**{player.ref.display}** · {current} → **{_target(progress, lang)}**"]
    details = _details(progress, lang, daily)
    if progress.percent is not None:
        details.insert(0, f"{progress_bar(progress.percent)} {progress.percent:.0%}")
    if details:
        lines.append(" · ".join(details))
    if phrase := _phrase(progress, lang, picker, comment):
        lines.append(phrase)
    return "\n".join(lines)


def _phrase(progress: Progress, lang: str, picker: VariantPicker, comment: bool) -> str | None:
    """Une phrase au plus. Dans la liste du serveur (comment=False), seulement pour un objectif terminé."""
    active = progress.goal.status == GoalStatus.ACTIVE and progress.state is not State.REACHED
    if active and comment and progress.inactive_days >= INACTIVE_DAYS:
        days, target = progress.inactive_days, _target(progress, lang)
        return picker.pick(progress.goal.guild_id, lang, "goal_inactive", days=days, target=target)
    return _state_message(progress, lang, picker) if comment or not active else None


def _sort_key(progress: Progress) -> tuple[int, float]:
    order = {GoalStatus.ACTIVE: 0, GoalStatus.ACHIEVED: 1, GoalStatus.FAILED: 2}[progress.goal.status]
    if progress.goal.status == GoalStatus.ACTIVE and progress.state is State.REACHED:
        order = 1
    percent = progress.percent if progress.percent is not None else -1e9  # non classés en dernier
    return order, -percent


def build_goals_embed(
    entries: list[tuple[TrackedPlayer, Progress]],
    title: str | None,
    lang: str,
    daily: bool = False,
    picker: VariantPicker | None = None,
    comment: bool = True,
) -> discord.Embed:
    """Une entrée par objectif, avec une phrase sauf si `comment` est faux.

    `picker` : celui du bot, pour varier les phrases d'un message à l'autre.
    """
    picker = picker or VariantPicker()
    entries = sorted(entries, key=lambda e: _sort_key(e[1]))[:MAX_ENTRIES]
    embed = discord.Embed(
        title=title,
        description="\n\n".join(
            goal_entry(player, progress, lang, daily, picker, comment) for player, progress in entries
        ),
        color=COLOR_INFO,
    )
    embed.set_footer(text="Solo/Duo")
    return embed


async def build_goals_card(
    entries: list[tuple[TrackedPlayer, Progress]],
    title: str | None,
    lang: str,
    daily: bool = False,
    picker: VariantPicker | None = None,
    comment: bool = True,
) -> tuple[discord.Embed, list[discord.File]]:
    """L'image montre la progression de chacun ; les phrases restent dans le message, avec le pseudo."""
    picker = picker or VariantPicker()
    entries = sorted(entries, key=lambda e: _sort_key(e[1]))[:MAX_ENTRIES]
    rows, phrases = [], []
    for player, progress in entries:
        if phrase := _phrase(progress, lang, picker, comment):
            phrases.append(phrase if len(entries) == 1 else f"**{player.ref.display}** · {phrase}")
        current, tier = progress.current, progress.goal.target_tier.upper()
        rows.append(
            GoalRow(
                name=player.riot_id,
                current=rank_label(current, lang) if current else t(lang, "unranked"),
                target=_target(progress, lang),
                current_emblem=images.rank_emblem(current.tier) if current else None,
                target_emblem=images.rank_emblem(tier),
                color=draw.TIER_COLORS.get(tier, draw.WHITE),
                percent=progress.percent,
                note=" · ".join(_details(progress, lang, daily)),
            )
        )
    # Version texte sans phrases : elles sont déjà dans le message.
    embed = build_goals_embed(entries, title, lang, daily, picker, comment=False)
    text = "\n".join(phrases)[:4096] or None
    return await draw.illustrate(embed, "goals", lambda: draw_goals(title or "", rows), text)
