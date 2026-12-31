"""Récap de session : découpage en sessions, verdict, et envoi par la boucle de suivi."""

from __future__ import annotations

import random
from datetime import datetime

import pytest

from database import GameStats
from embeds.session import build_session_embed, format_playtime
from i18n import VariantPicker
from leaderboard import TIMEZONE
from sessions import SESSION_GAP, Session, SessionGame, finished_sessions, split_sessions, verdict

from .conftest import GUILD_ID, PA, PB, embeds_of, variants_of

NOW = 1_800_000_000
GAME = 30 * 60


def games(results: str, end: int = NOW - 2 * SESSION_GAP, champion: str = "Ahri") -> list[SessionGame]:
    """Parties enchaînées (5 min de file entre deux), la dernière finie à `end` ; « V » = victoire."""
    n = len(results)
    return [
        SessionGame(
            match_id=f"EUW1_{end}_{i}",
            win=r == "V",
            ended_at=end - (n - 1 - i) * (GAME + 300),
            duration=GAME,
            champion=champion,
        )
        for i, r in enumerate(results)
    ]


@pytest.mark.parametrize(
    ("results", "key", "turning_point", "then"),
    [
        ("V", "session_one_win", 0, (0, 0)),
        ("D", "session_one_loss", 0, (0, 0)),
        ("VV", "session_flawless", 0, (0, 0)),
        ("VVV", "session_flawless", 0, (0, 0)),
        ("DDDD", "session_disaster", 0, (0, 0)),
        # L'exemple type : 2 victoires puis 4 défaites → il fallait s'arrêter après 2.
        ("VVDDDD", "session_should_have_stopped", 2, (2, 0)),
        ("VVVDDD", "session_should_have_stopped", 3, (3, 0)),
        ("VDDD", "session_should_have_stopped", 1, (1, 0)),
        ("VDVVDDDD", "session_should_have_stopped", 4, (3, 1)),
        ("DDDVVVV", "session_comeback", 3, (0, 3)),
        ("DVDDVVVV", "session_comeback", 4, (1, 3)),
        ("VVDVD", "session_good", 0, (0, 0)),
        ("VDVD", "session_even", 0, (0, 0)),
        ("DDDVVV", "session_even", 0, (0, 0)),  # remonté, mais pas dans le vert
        ("VDD", "session_bad", 0, (0, 0)),
        ("DVDDV", "session_bad", 0, (0, 0)),
    ],
)
def test_verdict(results, key, turning_point, then) -> None:
    v = verdict(games(results))
    assert (v.key, v.turning_point, (v.wins_then, v.losses_then)) == (key, turning_point, then)


def test_decoupage_en_sessions() -> None:
    soir = games("VVD", end=NOW - 5 * SESSION_GAP)
    nuit = games("DD", end=NOW - 2 * SESSION_GAP)
    # Moins d'1 h entre la fin d'une partie et le début de la suivante : même session.
    sessions = split_sessions([*nuit, *soir])
    assert [s.count for s in sessions] == [3, 2]
    assert sessions[0].games == tuple(soir)


def test_pause_d_une_heure_et_demie_meme_session() -> None:
    first = SessionGame("1", True, NOW, GAME)
    second = SessionGame("2", False, NOW + 90 * 60 + GAME, GAME)  # 1 h 30 de pause entre les deux
    third = SessionGame("3", False, second.ended_at + 121 * 60 + GAME, GAME)  # 2 h 01 de pause
    assert [s.count for s in split_sessions([first, second, third])] == [2, 1]


def test_session_en_cours_pas_encore_terminee() -> None:
    en_cours = games("VVVV", end=NOW - SESSION_GAP + 60)
    assert finished_sessions(en_cours, NOW) == []
    assert [s.count for s in finished_sessions(en_cours, NOW + 60)] == [4]


def test_resume_de_session() -> None:
    session = Session(
        (
            SessionGame("1", True, 1000, 1500, "Yasuo", lp_delta=20),
            SessionGame("2", False, 4000, 2100, "Ahri"),
            SessionGame("3", False, 7000, 1800, "Yasuo", lp_delta=-18),
            SessionGame("4", False, 9000, None, "Yasuo", lp_delta=-19),
        )
    )
    assert (session.wins, session.losses, session.lp) == (1, 3, -17)
    assert session.playtime == 1500 + 2100 + 1800 + 30 * 60
    assert session.results == "✅❌❌❌"
    assert session.top_champion() == ("Yasuo", 1, 2)
    assert Session(tuple(games("VD", champion=""))).top_champion() is None
    assert Session(tuple(games("VD"))).lp is None


def test_duree_de_jeu() -> None:
    assert format_playtime("fr", 45 * 60) == "45 min"
    assert format_playtime("fr", 3 * 3600 + 12 * 60) == "3 h 12"
    assert format_playtime("en", 3600 + 5 * 60) == "1h05"


def test_embed(bot, db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    (alice,) = db.list_players(GUILD_ID)
    session = Session(tuple(games("VVDDDD")))
    embed = build_session_embed(alice, session, "fr", VariantPicker(random.Random(0)))

    assert embed.title == "Session de Alice#EUW"
    first, icons, details = embed.description.split("\n")
    assert first in variants_of(
        "session_should_have_stopped",
        player="Alice#EUW",
        stop="2 parties",
        wins_then=2,
        losses_then=0,
        wins=2,
        losses=4,
        games="6 parties",
    )
    assert icons == "✅✅❌❌❌❌"
    assert details == "3 h 00 · Ahri"


def test_marathon(bot, db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    (alice,) = db.list_players(GUILD_ID)
    embed = build_session_embed(alice, Session(tuple(games("VDVDVDVV"))), "en", VariantPicker())
    # Une seule phrase : l'endurance remplace le verdict.
    assert embed.description.split("\n")[0] in variants_of(
        "session_marathon", "en", games="8 games", time="4h00"
    )


def test_phrases_de_classee_seulement_si_que_des_classees(bot, db) -> None:
    from dataclasses import replace

    db.add_player("Alice", "EUW", PA, GUILD_ID)
    (alice,) = db.list_players(GUILD_ID)
    ranked = [replace(g, queue_id=420, lp_delta=20) for g in games("VVVV")]
    mixed = [*ranked[:3], replace(ranked[3], queue_id=450)]
    ranked_texts = variants_of("session_flawless_ranked", games="4 parties")
    general = variants_of("session_flawless", games="4 parties")

    picker = VariantPicker(random.Random(0))
    for _ in range(60):
        text = build_session_embed(alice, Session(tuple(mixed)), "fr", picker).description.split("\n")[0]
        assert text in general
    seen = {
        build_session_embed(alice, Session(tuple(ranked)), "fr", picker).description.split("\n")[0]
        for _ in range(200)
    }
    assert seen <= ranked_texts and seen - general  # des phrases de classée finissent par sortir


@pytest.mark.parametrize(
    ("results", "lp", "ranked"),
    [
        ("VVDVD", 6, True),
        ("VVDVD", -4, False),
        ("VDD", -30, True),
        ("VDD", 3, False),
        ("VDVD", 9, True),
        ("V", None, False),
    ],
)
def test_phrases_de_classee_d_accord_avec_les_lp(bot, db, results, lp, ranked) -> None:
    """3 victoires et 2 défaites, mais des LP en moins : pas de « des LP en plus, on prend »."""
    from dataclasses import replace

    from embeds.session import _mode

    played = [replace(g, queue_id=420) for g in games(results)]
    session = Session((*played[:-1], replace(played[-1], lp_delta=lp)))
    assert _mode(session, session.verdict().key) == ("ranked" if ranked else None)


def test_soiree_et_dodo_seulement_la_nuit(bot, db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    (alice,) = db.list_players(GUILD_ID)
    night = variants_of("session_bad_night", wins=1, losses=2) - variants_of("session_bad", wins=1, losses=2)

    def texts(hour: int) -> set[str]:
        end = int(datetime(2026, 3, 4, hour, 30, tzinfo=TIMEZONE).timestamp())
        session, picker = Session(tuple(games("VDD", end))), VariantPicker()
        return {
            build_session_embed(alice, session, "fr", picker).description.split("\n")[0] for _ in range(200)
        }

    assert not texts(14) & night
    assert texts(23) & night


# ── Dans la boucle de suivi ─────────────────────────────────
def record(db, puuid: str, session: list[SessionGame], lp: int | None = None) -> None:
    for game in session:
        db.record_match_result(
            puuid,
            GUILD_ID,
            game.match_id,
            game.win,
            game.ended_at,
            stats=GameStats(5, 2, 7, 20, game.champion or "Ahri", 100),
            lp_delta=lp,
            duration=game.duration,
        )


async def test_recap_poste_une_fois_apres_deux_heures(tracked_bot, tracking, db, channel) -> None:
    await tracking.run_cycle(now=NOW)  # premier passage : repère posé, rien à dire
    record(db, PA, games("VVDDDD", end=NOW + 60), lp=-10)

    await tracking.run_cycle(now=NOW + 60 + SESSION_GAP - 120)  # 1 h 58 après : peut-être pas fini
    assert channel.sent == []

    await tracking.run_cycle(now=NOW + 60 + SESSION_GAP)
    (recap,) = channel.sent
    embed = embeds_of(recap)[0]
    assert embed.title == "Session de Alice#EUW"
    assert "**−60 LP** · " in embed.description
    assert recap["allowed_mentions"].users is False

    await tracking.run_cycle(now=NOW + 3 * SESSION_GAP)
    assert len(channel.sent) == 1  # pas deux fois le même récap


async def test_une_seule_partie_suffit(tracked_bot, tracking, db, channel) -> None:
    await tracking.run_cycle(now=NOW)
    record(db, PA, games("D", end=NOW + 60))
    await tracking.run_cycle(now=NOW + 60 + SESSION_GAP)
    (recap,) = channel.sent
    assert embeds_of(recap)[0].description.split("\n")[0] in variants_of(
        "session_one_loss", player="Alice#EUW"
    )
    # La session est close : les parties suivantes forment une nouvelle session.
    record(db, PA, games("VVV", end=NOW + 4 * SESSION_GAP))
    await tracking.run_cycle(now=NOW + 6 * SESSION_GAP)
    assert len(channel.sent) == 2
    assert "✅✅✅" in embeds_of(channel.sent[1])[0].description


async def test_parties_d_avant_le_deploiement_ignorees(tracked_bot, tracking, db, channel) -> None:
    record(db, PB, games("DDDD", end=NOW - 2 * SESSION_GAP))
    await tracking.run_cycle(now=NOW)
    await tracking.run_cycle(now=NOW + SESSION_GAP)
    assert channel.sent == []


async def test_vieille_session_sans_recap(tracked_bot, tracking, db, channel) -> None:
    """Bot arrêté toute la nuit : la session de la veille n'est pas racontée au réveil."""
    await tracking.run_cycle(now=NOW)
    record(db, PA, games("VVV", end=NOW + 60))
    await tracking.run_cycle(now=NOW + 13 * 3600)
    assert channel.sent == []
    assert db.session_recap_at(PA, GUILD_ID) == NOW + 60


async def test_duree_enregistree_avec_le_resultat(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    await tracking.run_cycle()
    (game,) = db.games_after(PA, GUILD_ID, 0)
    assert (game.match_id, game.duration, game.champion) == ("EUW1_200", 1800, "Ahri")


def test_les_verdicts_ne_repetent_pas_le_pseudo() -> None:
    """Le pseudo est déjà dans le titre du récap (« Fin de session pour … »)."""
    from i18n import MESSAGE_VARIANTS

    for key, texts in MESSAGE_VARIANTS.items():
        if key.startswith("session_"):
            for lang, variants in texts.items():
                for text in variants:
                    assert "{player}" not in text, (key, lang, text)
