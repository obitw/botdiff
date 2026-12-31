"""Toutes les alertes que /test_alert sait simuler, rendues par le vrai code avec des données fictives."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

import discord

from daily_lp import DayLp
from database import PlayedGame, PlayerResults, TrackedPlayer
from goals import Goal, evaluate, target_label
from i18n import VariantPicker, t, variant_key
from leaderboard import TIMEZONE, Week
from models import QUEUE_RANKED_SOLO, LiveGame, LiveParticipant, Match, PlayerRef
from ranks import LpChange, Rank, RankChange

from .alerts import Cards, build_goal_reached_card, build_rank_change_card, build_tilt_card
from .daily_lp import build_daily_lp_card
from .example import EXAMPLE_MATCH, EXAMPLE_MATCH_ID, EXAMPLE_PLAYER, build_example_session
from .goals import build_goals_card
from .leaderboard import build_week_cards
from .live import build_live_card
from .match import alert_text, build_match_embed
from .predictions import prediction_view
from .views import MatchDetailsButton

FRIENDS = (PlayerRef("Kaelis", "DEMO", "example-Jinx"), PlayerRef("Tobi", "DEMO", "example-Thresh"))
AHRI_ID = 103
LOSSES = 4  # comme une vraie alerte tilt


@dataclass(frozen=True)
class Example:
    """Contenu d'une alerte, prêt pour card_message."""

    text: str | None
    embeds: list[discord.Embed] = field(default_factory=list)
    files: list[discord.File] = field(default_factory=list)
    view: discord.ui.View | None = None


@dataclass(frozen=True)
class Context:
    player: PlayerRef
    guild_id: int
    picker: VariantPicker
    lang: str
    signed: bool  # envoyée au nom du joueur, voir PlayerRef.label

    def pick(self, key: str, **values: object) -> str:
        return self.picker.pick(self.guild_id, self.lang, key, **values)

    def tracked(self, rank: Rank, streak: int = 0, ref: PlayerRef | None = None) -> TrackedPlayer:
        ref = ref or self.player
        return TrackedPlayer(
            ref.riot_id,
            ref.tag,
            ref.puuid,
            self.guild_id,
            None,
            streak,
            rank.tier,
            rank.division,
            rank.lp,
            ref.discord_id,
        )


# ── Parties ─────────────────────────────────────────────────
def _match_for(players: list[PlayerRef], **changes: object) -> Match:
    """La partie d'exemple, jouée par ces joueurs (Ahri, puis Jinx). `changes` : stats du premier."""
    seats = dict(zip((EXAMPLE_PLAYER.puuid, FRIENDS[0].puuid), players, strict=False))
    participants = []
    for p in EXAMPLE_MATCH.participants:
        if p.puuid == EXAMPLE_PLAYER.puuid:
            p = replace(p, **changes)  # type: ignore[arg-type]
        participants.append(replace(p, puuid=seats[p.puuid].puuid) if p.puuid in seats else p)
    return replace(EXAMPLE_MATCH, participants=tuple(participants))


async def _game(
    ctx: Context, match: Match, players: list[PlayerRef], streak: int, lp: LpChange, details: bool = False
) -> Example:
    first = players[0].puuid
    embeds, files, _ = await build_match_embed(match, players, {first: streak}, {first: lp}, ctx.lang)
    text = alert_text(match, players, ctx.picker, ctx.guild_id, ctx.lang, ctx.signed)
    view = None
    if details:  # le bouton montre la partie d'exemple : seulement si ses stats n'ont pas changé
        view = discord.ui.View(timeout=None)
        view.add_item(MatchDetailsButton(EXAMPLE_MATCH_ID, ctx.lang))
    return Example(text, embeds, files, view)


async def _win(ctx: Context) -> Example:
    lp = LpChange(Rank("GOLD", "II", 33), Rank("GOLD", "II", 54))
    return await _game(ctx, _match_for([ctx.player]), [ctx.player], 4, lp, details=True)


async def _loss(ctx: Context) -> Example:
    match = _match_for(
        [ctx.player], champion="Yasuo", name="Yasuo", kills=1, deaths=11, assists=3,
        damage=9800, cs=141, vision=9, items=(6673, 3006, 3031, 3340), gold=7920,
    )  # fmt: skip
    # La partie d'exemple est gagnée par l'équipe du joueur : on inverse le résultat.
    match = replace(match, participants=tuple(replace(p, win=not p.win) for p in match.participants))
    lp = LpChange(Rank("SILVER", "I", 88), Rank("SILVER", "I", 70))
    return await _game(ctx, match, [ctx.player], -3, lp)


async def _duo(ctx: Context) -> Example:
    players = [ctx.player, FRIENDS[0]]
    lp = LpChange(Rank("GOLD", "II", 33), Rank("GOLD", "II", 54))
    return await _game(ctx, _match_for(players), players, 4, lp, details=True)


async def _penta(ctx: Context) -> Example:
    lp = LpChange(Rank("GOLD", "II", 33), Rank("GOLD", "II", 54))
    match = _match_for([ctx.player], largest_multi_kill=5)
    return await _game(ctx, match, [ctx.player], 4, lp, details=True)


async def _live(ctx: Context) -> Example:
    seat = LiveParticipant(ctx.player.puuid, AHRI_ID, 100)
    game = LiveGame(0, QUEUE_RANKED_SOLO, "MATCHED_GAME", "CLASSIC", (seat,), int(time.time()))
    embed, files = await build_live_card(game, [ctx.tracked(Rank("GOLD", "II", 54), 3)], ctx.lang)
    text = ctx.pick(variant_key("game_started", game.mode), names=ctx.player.cited(ctx.signed))
    # Partie inconnue du bot : cliquer répond que les votes sont fermés.
    return Example(text, [embed], files, prediction_view(0, {100}, ctx.lang))


async def _session(ctx: Context) -> Example:
    embed, files = await build_example_session(ctx.guild_id, ctx.picker, ctx.lang, ctx.signed, ctx.player)
    return Example(None, [embed], files)


# ── Rangs, objectifs et tilt ────────────────────────────────
def _with_text(text: str, cards: Cards) -> Example:
    """La phrase est déjà dans la carte, sauf si elle n'a pas pu être dessinée."""
    embeds, files = cards
    return Example(None if embeds else text, embeds, files)


def _rank(old: Rank, new: Rank, champion: str = "Ahri") -> Callable[[Context], Awaitable[Example]]:
    async def build(ctx: Context) -> Example:
        change = RankChange(ctx.player, old, new)
        text = change.message(ctx.lang, ctx.picker.index(ctx.guild_id, ctx.lang, change.key), ctx.signed)
        if not change.tier_changed:
            return Example(text)
        return _with_text(
            text, await build_rank_change_card(text, old, new, change.promoted, ctx.lang, champion)
        )

    return build


def _goal_text(ctx: Context, key: str, target: Rank, remaining: int) -> str:
    member = f"<@{ctx.player.discord_id}>" if ctx.player.discord_id and not ctx.signed else ""
    name = ctx.player.label(ctx.signed) if ctx.signed else ctx.player.display
    label = target_label(target.tier, target.division, ctx.lang)
    return ctx.pick(key, who=member, player=name, target=label, remaining=remaining).replace("  ", " ")


async def _goal_reached(ctx: Context) -> Example:
    target = Rank("DIAMOND", "IV")
    text = _goal_text(ctx, "goal_reached_alert", target, 0)
    return _with_text(text, await build_goal_reached_card(text, target, ctx.lang, "Ahri"))


async def _goal_close(ctx: Context) -> Example:
    return Example(_goal_text(ctx, "goal_close_alert", Rank("DIAMOND", "IV"), 22))


async def _tilt(ctx: Context) -> Example:
    text = ctx.pick("tilt_ranked", player=ctx.player.label(ctx.signed), count=LOSSES)
    return _with_text(text, await build_tilt_card(text, LOSSES, ctx.lang))


# ── Messages du serveur ─────────────────────────────────────
async def _daily_lp(ctx: Context) -> Example:
    days = [DayLp(ctx.player, 41, 3, 1), DayLp(FRIENDS[0], -4, 1, 1), DayLp(FRIENDS[1], -61, 0, 3)]
    yesterday = datetime.now(TIMEZONE).date() - timedelta(days=1)
    embed, files = await build_daily_lp_card(days, yesterday, ctx.guild_id, ctx.picker, ctx.lang)
    return Example(None, [embed], files)


async def _leaderboard(ctx: Context) -> Example:
    me, duo, feeder = ctx.player, *FRIENDS
    results = [
        PlayerResults(ref.riot_id, ref.tag, ref.puuid, games, wins)
        for ref, games, wins in ((me, 23, 15), (duo, 19, 11), (feeder, 14, 5))
    ]
    games = [
        PlayedGame(ref.riot_id, ref.tag, ref.puuid, f"EXAMPLE_{n}", win, *kda, vision, champion, 100, lp)
        for ref, n, win, kda, vision, champion, lp in (
            (me, 1, True, (11, 3, 9), 22, "Ahri", 21), (duo, 1, True, (9, 4, 12), 14, "Jinx", 20),
            (me, 2, True, (7, 2, 11), 24, "Ahri", 22), (duo, 2, True, (6, 5, 8), 12, "Jinx", 19),
            (me, 3, True, (9, 4, 6), 19, "Ahri", 20), (feeder, 4, False, (1, 11, 3), 6, "Yasuo", -20),
            (feeder, 5, False, (2, 9, 4), 7, "Yasuo", -21), (feeder, 6, False, (4, 10, 2), 5, "Yasuo", -19),
        )
    ]  # fmt: skip
    week = Week.containing(datetime.now(TIMEZONE), weeks_ago=1)
    title = t(ctx.lang, "leaderboard_last")
    return Example(None, *await build_week_cards(results, games, week, title, ctx.lang, animated=True))


async def _goals(ctx: Context) -> Example:
    now = datetime.now(TIMEZONE)
    created, played = (int((now - delta).timestamp()) for delta in (timedelta(days=12), timedelta(hours=5)))
    entries = []
    for ref, rank, target, start, days in (
        (ctx.player, Rank("GOLD", "I", 12), Rank("PLATINUM", "IV"), Rank("GOLD", "III", 50), 26),
        (FRIENDS[0], Rank("GOLD", "IV", 62), Rank("GOLD", "I"), Rank("GOLD", "IV", 10), None),
        (FRIENDS[1], Rank("SILVER", "I", 88), Rank("GOLD", "IV"), Rank("SILVER", "II", 50), 9),
    ):
        deadline = (now + timedelta(days=days)).date() if days else None
        goal = Goal(
            ref.puuid, ctx.guild_id, target.tier, target.division,
            start.total_lp, rank.total_lp - 21, deadline, created, played,
        )  # fmt: skip
        entries.append((ctx.tracked(rank, ref=ref), evaluate(goal, rank, now)))
    title = t(ctx.lang, "goal_reminder_title")
    embed, files = await build_goals_card(entries, title, ctx.lang, daily=True, picker=ctx.picker)
    return Example(None, [embed], files)


BUILDERS: dict[str, Callable[[Context], Awaitable[Example]]] = {
    "game": _win,
    "loss": _loss,
    "duo": _duo,
    "penta": _penta,
    "live": _live,
    "tier_up": _rank(Rank("GOLD", "I", 95), Rank("PLATINUM", "IV", 14)),
    "tier_down": _rank(Rank("GOLD", "IV", 0), Rank("SILVER", "I", 75), "Yasuo"),
    "rank_up": _rank(Rank("GOLD", "II", 90), Rank("GOLD", "I", 12)),
    "rank_down": _rank(Rank("GOLD", "II", 0), Rank("GOLD", "III", 75)),
    "goal": _goal_reached,
    "goal_close": _goal_close,
    "tilt": _tilt,
    "session": _session,
    "daily_lp": _daily_lp,
    "leaderboard": _leaderboard,
    "goals": _goals,
}
# Envoyés par le bot, pas au nom d'un joueur.
SERVER_ALERTS = frozenset({"daily_lp", "leaderboard", "goals"})
ANIMATED_ALERTS = ("penta", "tier_up", "tier_down", "goal", "tilt", "leaderboard")


async def build_example(kind: str, ctx: Context) -> Example:
    return await BUILDERS[kind](ctx)
