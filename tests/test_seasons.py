"""Nouvelle saison : la remise à zéro des rangs n'est pas une défaite, et le rang final est gardé."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

import cogs.tracking as tracking_mod
from daily_lp import compute_day
from goals import Goal, GoalStatus
from leaderboard import TIMEZONE, compute_awards
from lp_history import DAY
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO
from ranks import Rank
from riot_api import RiotAPIError
from seasons import SEASON, is_newer_season, season_reset

from .conftest import (
    CHANNEL_2,
    GUILD_2,
    GUILD_ID,
    PA,
    PB,
    USER_ID,
    FakeInteraction,
    embeds_of,
    files_of,
    invoke,
    variants_of,
)
from .test_goals import action, choice

IRON = ("IRON", "IV")


@pytest.fixture(autouse=True)
def before_the_end(monkeypatch) -> None:
    """La saison n'est pas finie, quel que soit le jour où les tests tournent."""
    end = datetime.now(TIMEZONE) + timedelta(hours=1)
    monkeypatch.setattr(tracking_mod, "SEASON_END", end)
    monkeypatch.setattr(tracking_mod, "SEASON_SAVE_UNTIL", end + timedelta(hours=12))
    monkeypatch.setattr(tracking_mod, "SEASON_FORGOTTEN", end + timedelta(days=90))
    monkeypatch.setattr(tracking_mod, "SEASON_SAVE_PAUSE_S", 0)


def season_over(monkeypatch) -> None:
    monkeypatch.setattr(tracking_mod, "SEASON_END", datetime.now(TIMEZONE) - timedelta(hours=1))


def reset(riot, puuid: str, match_id: str, games: int = 1, rank=IRON, lp: int = 0) -> None:
    """Partie de la nouvelle saison : Riot rend un rang remis à zéro."""
    riot.match_ids[puuid] = [match_id, *riot.match_ids[puuid]]
    riot.ranks[puuid], riot.lps[puuid], riot.season_games[puuid] = rank, lp, games


@pytest.mark.parametrize(
    "old, new, games, expected",
    [
        (Rank("GOLD", "II", 40, 200), Rank("IRON", "IV", 0, 1), 1, True),
        (Rank("MASTER", "I", 300), Rank("IRON", "IV", 0), 1, True),
        (Rank("GOLD", "II", 40), Rank("GOLD", "IV", 90), 1, True),  # deux divisions en une partie
        (Rank("GOLD", "II", 0), Rank("GOLD", "III", 75, 201), 1, False),  # une défaite
        (Rank("PLATINUM", "IV", 0), Rank("GOLD", "I", 75, 201), 1, False),
        (Rank("MASTER", "I", 0), Rank("DIAMOND", "I", 75, 201), 1, False),
        (Rank("CHALLENGER", "I", 900), Rank("MASTER", "I", 300, 201), 1, False),
        (Rank("DIAMOND", "II", 40), Rank("DIAMOND", "IV", 10, 151), 1, False),  # decay, puis une partie
        (Rank("DIAMOND", "I", 40), Rank("PLATINUM", "I", 10, 151), 1, True),
        (Rank("SILVER", "IV", 0), Rank("PLATINUM", "IV", 0, 201), 1, False),  # une montée
        (Rank("GOLD", "II", 0), Rank("GOLD", "IV", 75, 205), 5, False),  # cinq défaites, bot arrêté
        (
            Rank("IRON", "III", 60, 90),
            Rank("IRON", "IV", 0, 1),
            1,
            True,
        ),  # une seule division, vu au compteur
        (Rank("BRONZE", "IV", 0, 90), Rank("IRON", "II", 50, 5), 5, True),
        (None, Rank("IRON", "IV", 0, 1), 1, False),  # premier rang connu
    ],
)
def test_reconnait_un_reset(old, new, games, expected) -> None:
    assert season_reset(old, new, games) is expected


def test_rang_d_une_saison_plus_recente() -> None:
    final = Rank("DIAMOND", "I", 20, 200)
    assert is_newer_season(final, Rank("IRON", "IV", 0, 3))
    assert not is_newer_season(final, Rank("DIAMOND", "IV", 20, 200))  # decay : la saison continue
    assert is_newer_season(Rank("GOLD", "I", 20), Rank("IRON", "IV", 0, 3))  # compteur inconnu
    assert is_newer_season(final, Rank("IRON", "IV", 0, 201))  # compteur pas remis à zéro par Riot


async def test_ni_descente_ni_lp_perdus(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()  # Alice : Gold I 50 LP
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()

    (alert,) = channel.sent  # la partie, sans alerte de descente
    (card,) = embeds_of(alert)
    assert "Fer IV, 0 LP" in card.description and "−" not in card.description
    assert alert["content"].split("\n")[0] in variants_of(
        "game_won", names="**Alice#EUW**"
    )  # rien sur les LP
    games = db.games_between(GUILD_ID, 0, int(time.time()) + 60)
    assert [g.lp_delta for g in games] == [None]
    assert compute_day(games) == []
    assert all("LP" not in award.value for award in compute_awards(games))
    alice = next(p for p in db.list_players(GUILD_ID) if p.puuid == PA)
    assert (alice.solo_tier, alice.solo_rank, alice.solo_lp) == ("IRON", "IV", 0)


async def test_la_partie_suivante_compte(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    reset(riot, PB, "EUW1_300")
    await tracking.run_cycle()
    reset(riot, PB, "EUW1_301", games=2, lp=45)
    await tracking.run_cycle()
    assert "**+45 LP** · Fer IV, 45 LP" in embeds_of(channel.sent[-1])[0].description


async def test_plusieurs_parties_dans_le_meme_cycle(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    reset(riot, PB, "EUW1_300")
    reset(riot, PB, "EUW1_301", games=2, rank=("IRON", "III"), lp=10)
    await tracking.run_cycle()
    assert len(channel.sent) == 2
    assert all("−" not in embeds_of(m)[0].description for m in channel.sent)


async def test_reset_flex(tracked_bot, tracking, riot, db, channel) -> None:
    riot.flex_ranks[PA] = ("GOLD", "II", 80)
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_440", "EUW1_100"]
    riot.flex_ranks[PA] = (*IRON, 0)
    await tracking.run_cycle()
    assert len(channel.sent) == 1
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_FLEX) == Rank("GOLD", "II", 80)
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) == Rank("GOLD", "I", 50)


async def test_objectif_repart_du_nouveau_rang(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1000, None, 0)
    db.update_goal(PA, GUILD_ID, close_alert_sent=1, last_lp=1550)
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()
    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert (goal.status, goal.start_lp, goal.last_lp) == (GoalStatus.ACTIVE, 0, 0)
    assert goal.close_alert_sent is False

    await tracking.post_goal_reminders()
    text = embeds_of(channel.sent[-1])[0].description
    assert "0 LP depuis hier" in text and "−" not in text


async def test_objectif_deja_atteint_intact(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    db.set_goal(PA, GUILD_ID, "GOLD", "I", 1000, None, 0)
    db.update_goal(PA, GUILD_ID, status=GoalStatus.ACHIEVED)
    before = db.get_goal(PA, GUILD_ID)
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()
    assert db.get_goal(PA, GUILD_ID) == before


async def test_objectif_fixe_avant_la_premiere_partie(
    tracked_bot, tracking, cmds, riot, db, monkeypatch
) -> None:
    """Riot ne donne plus de rang : celui de la saison d'avant ne rend pas l'objectif « atteint »."""
    await tracking.run_cycle()
    db.link_discord(PA, GUILD_ID, USER_ID)

    async def unranked(*_) -> list:
        return []

    monkeypatch.setattr(riot, "get_league_entries_by_puuid", unranked)
    riot._ttl_cache.clear()
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("SILVER"), None, None, None, None)
    show = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, show, action("show"), None, None, None, None, None)
    assert "Non classé" in embeds_of(show.sent[0])[0].description


async def test_courbe_repart_de_zero(tracked_bot, tracking, riot, cmds, db) -> None:
    now = int(time.time())
    for days, total in ((20, 1500), (10, 1580), (5, 1550)):
        db.record_lp(PA, QUEUE_RANKED_SOLO, total, now - days * DAY)
    await tracking.run_cycle()
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()
    assert [p.total for p in db.lp_history(PA, QUEUE_RANKED_SOLO)] == [0]
    db.record_lp(PA, QUEUE_RANKED_SOLO, 45, now + 60)
    assert [p.total for p in db.lp_history(PA, QUEUE_RANKED_SOLO)] == [0, 45]

    riot.lps[PA], riot.season_games[PA] = 45, 2
    riot._ttl_cache.clear()
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, "Alice")
    fields = {f.name: f.value for f in embeds_of(it.sent[0])[0].fields}
    assert "**+45 LP**" in fields["Évolution des LP"] and "−" not in fields["Évolution des LP"]


async def test_profil_avant_que_le_bot_voie_la_partie(tracked_bot, riot, cmds, db) -> None:
    db.record_lp(PA, QUEUE_RANKED_SOLO, 1500, int(time.time()) - DAY)
    riot.ranks[PA], riot.lps[PA], riot.season_games[PA] = IRON, 0, 1
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, "Alice")
    assert "Évolution des LP" not in {f.name for f in embeds_of(it.sent[0])[0].fields}


async def test_joueur_sur_deux_serveurs(tracked_bot, tracking, riot, db, channel, channel_2) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.set_channel(GUILD_2, CHANNEL_2)
    await tracking.run_cycle()
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()
    assert len(channel.sent) == len(channel_2.sent) == 1
    assert [p.total for p in db.lp_history(PA, QUEUE_RANKED_SOLO)] == [0]


async def test_vraie_descente_toujours_annoncee(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()  # Bob : Silver II
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]
    riot.ranks[PB], riot.lps[PB] = ("SILVER", "III"), 75
    await tracking.run_cycle()
    assert len(channel.sent) == 2 and not files_of(channel.sent[1])


# ── Rang final ──────────────────────────────────────────────
async def test_rang_final_releve(tracked_bot, tracking, riot, db, monkeypatch) -> None:
    riot.flex_ranks[PA] = ("SILVER", "I", 80)
    await tracking.save_season_ranks()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) == Rank("GOLD", "I", 50)
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_FLEX) == Rank("SILVER", "I", 80)

    riot.ranks[PA] = ("SILVER", "I")  # decay : même nombre de parties
    await tracking.save_season_ranks()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) == Rank("SILVER", "I", 50)

    season_over(monkeypatch)
    riot.ranks[PA], riot.season_games[PA] = IRON, 3
    await tracking.save_season_ranks()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) == Rank("SILVER", "I", 50)


async def test_rang_final_apres_une_derniere_partie(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]
    riot.lps[PB], riot.season_games[PB] = 30, 19
    await tracking.run_cycle()
    assert db.season_rank(SEASON, PB, QUEUE_RANKED_SOLO) == Rank("SILVER", "II", 30)


async def test_premier_rang_de_la_nouvelle_saison_pas_garde(
    tracked_bot, tracking, riot, db, monkeypatch
) -> None:
    season_over(monkeypatch)
    riot.ranks[PA] = IRON
    await tracking.save_season_ranks()
    await tracking.run_cycle()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) is None


async def test_bot_arrete_a_la_fin_de_la_saison(tracked_bot, tracking, riot, db, monkeypatch) -> None:
    """Rien n'a été relevé : le dernier rang connu sert de rang final."""
    await tracking.run_cycle()
    with db.conn:
        db.conn.execute("DELETE FROM season_ranks")
    season_over(monkeypatch)
    reset(riot, PA, "EUW1_200")
    await tracking.run_cycle()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) == Rank("GOLD", "I", 50)


async def test_une_erreur_n_arrete_pas_le_releve(tracked_bot, tracking, riot, db, monkeypatch) -> None:
    entries = riot.get_league_entries_by_puuid

    async def failing(platform, puuid):
        if puuid == PA:
            raise RiotAPIError(503, "down")
        return await entries(platform, puuid)

    monkeypatch.setattr(riot, "get_league_entries_by_puuid", failing)
    await tracking.save_season_ranks()
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) is None
    assert db.season_rank(SEASON, PB, QUEUE_RANKED_SOLO) == Rank("SILVER", "II", 50)


def test_rang_final_efface_avec_le_compte(db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.save_season_rank(SEASON, PA, QUEUE_RANKED_SOLO, Rank("GOLD", "I", 50, 120))
    db.remove_player("Alice", "EUW", GUILD_ID)
    assert db.season_rank(SEASON, PA, QUEUE_RANKED_SOLO) is None
