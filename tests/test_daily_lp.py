"""Bilan LP du jour : calcul, embed et envoi après minuit."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from daily_lp import DayLp, compute_day, day_bounds
from embeds.daily_lp import MAX_LINES, build_daily_lp_embed
from i18n import VariantPicker
from leaderboard import TIMEZONE
from models import PlayerRef

from .conftest import CHANNEL_2, GUILD_2, GUILD_ID, PA, PB, embeds_of, variants_of

DAY = date(2026, 12, 7)
START, END = day_bounds(DAY)
NIGHT = datetime(2026, 12, 8, 0, 15, tzinfo=TIMEZONE)


def play(db, puuid: str, at: int, win: bool, lp: int | None, queue: int = 420, guild: int = GUILD_ID) -> None:
    db.record_match_result(puuid, guild, f"EUW1_{at}", win, at, lp_delta=lp, queue_id=queue)


def test_bornes_du_jour() -> None:
    assert END - START == 24 * 3600
    start, end = day_bounds(date(2026, 3, 29))  # passage à l'heure d'été
    assert end - start == 23 * 3600


def test_calcul(tracked_bot, db) -> None:
    play(db, PA, START, True, 21)
    play(db, PA, START + 100, False, None)  # LP inconnus : comptée dans le bilan, pas dans les LP
    play(db, PA, END - 1, False, -18)
    play(db, PA, START - 1, True, 100)  # la veille
    play(db, PA, END, True, 100)  # le lendemain
    play(db, PA, START + 200, True, None, queue=440)  # Flex
    play(db, PB, START + 300, True, 25)
    days = compute_day(db.games_between(GUILD_ID, START, END))
    assert [(d.ref.display, d.lp, d.wins, d.losses) for d in days] == [
        ("Bob#EUW", 25, 1, 0),
        ("Alice#EUW", 3, 1, 2),
    ]


def test_joueur_sans_lp_connus_omis(tracked_bot, db) -> None:
    play(db, PA, START, True, None)
    assert compute_day(db.games_between(GUILD_ID, START, END)) == []


async def test_envoi_apres_minuit(tracked_bot, tracking, db, channel, channel_2) -> None:
    db.set_channel(GUILD_2, CHANNEL_2)  # personne n'y a joué
    play(db, PA, START + 100, True, 21)
    play(db, PB, START + 200, False, -30)
    await tracking.post_daily_lp(now=NIGHT)
    (msg,) = channel.sent
    embed = embeds_of(msg)[0]
    assert embed.title == "🌃  Bilan LP du 7 décembre"
    lines = embed.description.split("\n")
    assert lines[0] in variants_of("daily_lp_down", lp=9)
    assert lines[2:] == [
        "📈 **Alice#EUW** : **+21 LP** · 1V / 0D",
        "📉 **Bob#EUW** : **−30 LP** · 0V / 1D",
        "",
        "🧮 Total du serveur : **−9 LP**",
    ]
    assert channel_2.sent == []


async def test_reglage_desactive(tracked_bot, tracking, db, channel) -> None:
    play(db, PA, START + 100, True, 21)
    db.set_option(GUILD_ID, "daily_lp", False)
    await tracking.post_daily_lp(now=NIGHT)
    assert channel.sent == []


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_embed(lang) -> None:
    def embed(*lps: int):
        days = [DayLp(PlayerRef(f"J{i}", "EUW", str(i)), lp, 1, 1) for i, lp in enumerate(lps)]
        return build_daily_lp_embed(days, DAY, GUILD_ID, VariantPicker(), lang)

    alone = embed(12).description.split("\n")
    assert alone[0] in variants_of("daily_lp_up", lang, lp=12)
    assert len(alone) == 3  # un seul joueur : pas de total
    assert embed(5, 0, -5).description.startswith("0 LP")
    assert embed(*[1] * 60).description.count("📈 **J") == MAX_LINES
