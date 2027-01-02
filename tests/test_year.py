"""Récap de l'année (/recap) : récupération de l'historique la nuit, calculs et carte."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime
from typing import Any

import pytest

import year_history
from leaderboard import TIMEZONE
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO, PlayerRef
from ranks import Rank
from riot_api import RateLimiter, RiotAPIError
from seasons import SEASON
from year_history import YEAR, YEAR_END, YEAR_START, HalfQuota, YearHistory, is_night
from year_recap import YearGame, compute_recap

from .conftest import (
    GUILD_2,
    GUILD_ID,
    PA,
    PB,
    FakeInteraction,
    FakeRiot,
    embeds_of,
    files_of,
    invoke,
    make_match,
    make_participant,
    texts_of,
)

ALICE, BOB = PlayerRef("Alice", "EUW", PA), PlayerRef("Bob", "EUW", PB)
NOON = YEAR_START + 12 * 3600


class YearRiot(FakeRiot):
    """Un historique par file, rendu par pages comme le fait Riot."""

    def __init__(self) -> None:
        super().__init__()
        self.games: dict[str, dict[str, Any]] = {}
        self.lists: dict[tuple[str, int], list[str]] = {}
        self.fail: dict[str, RiotAPIError] = {}
        self.asked: Counter[str] = Counter()
        self.pages: list[dict[str, Any]] = []

    def add(self, match_id: str, *players: dict[str, Any], queue: int = 420, **info: Any) -> None:
        match = make_match(match_id, list(players), queue=queue)
        match["info"] |= {"gameEndTimestamp": (NOON + len(self.games) * 3600) * 1000, **info}
        self.games[match_id] = match
        for player in players:
            self.lists.setdefault((player["puuid"], queue), []).append(match_id)

    async def get_match_ids(self, puuid, count=5, start=0, queue=None, start_time=None, end_time=None):
        self.pages.append({"puuid": puuid, "start": start, "queue": queue, "period": (start_time, end_time)})
        if puuid in self.fail_match_ids:
            raise self.fail_match_ids[puuid]
        return self.lists.get((puuid, queue), [])[start : start + count]

    async def get_match_detail(self, match_id: str):
        self.asked[match_id] += 1
        if match_id in self.fail:
            raise self.fail[match_id]
        return self.games[match_id]


@pytest.fixture
def year_riot(monkeypatch) -> YearRiot:
    monkeypatch.setattr(year_history, "ERROR_PAUSE_S", 0)
    monkeypatch.setattr(year_history, "REFUSED_PAUSE_S", 0)
    return YearRiot()


def always() -> bool:
    return True


def steps(count: int):
    """Autorise `count` étapes, puis plus rien : la nuit est finie, ou le bot s'arrête."""
    left = iter(range(count))
    return lambda: next(left, None) is not None


def games_of(db, guild_id: int = GUILD_ID) -> list[YearGame]:
    return db.year_games(guild_id, YEAR_START, YEAR_END)


# ── Récupération ────────────────────────────────────────────
async def test_historique_complet(tracked_bot, db, year_riot) -> None:
    year_riot.add(
        "EUW1_1",
        {**make_participant(PA, 100, True, deaths=3), "pentaKills": 2},
        make_participant(PB, 100, True, "Lux"),
        make_participant("inconnu", 200, False),
    )
    year_riot.add("EUW1_2", make_participant(PB, 100, False, "Zed"), queue=440)
    await YearHistory(year_riot, db).run(always)

    games = {(g.puuid, g.match_id): g for g in games_of(db)}
    assert set(games) == {(PA, "EUW1_1"), (PB, "EUW1_1"), (PB, "EUW1_2")}  # jamais les inconnus
    first = games[PA, "EUW1_1"]
    assert (first.win, first.deaths, first.pentas, first.champion, first.team_id) == (True, 3, 2, "Ahri", 100)
    assert (first.duration, first.ended_at) == (1800, NOON)
    assert year_riot.asked == {"EUW1_1": 1, "EUW1_2": 1}  # une partie commune : une seule requête
    assert {p["period"] for p in year_riot.pages} == {(YEAR_START, YEAR_END)}

    await YearHistory(year_riot, db).run(always)  # nuit suivante : plus rien à demander
    assert year_riot.asked.total() == 2


async def test_listes_de_plus_de_cent_parties(tracked_bot, db, year_riot) -> None:
    for i in range(230):
        year_riot.add(f"EUW1_{i}", make_participant(PA, 100, True))
    await YearHistory(year_riot, db).run(steps(2))  # les deux listes seulement
    assert [p["start"] for p in year_riot.pages if (p["puuid"], p["queue"]) == (PA, 420)] == [0, 100, 200]
    assert db.year_progress(GUILD_ID, YEAR) == {PA: (0, 230), PB: (0, 0)}


async def test_reprise_apres_un_redemarrage(tracked_bot, db, year_riot) -> None:
    for i in range(5):
        year_riot.add(f"EUW1_{i}", make_participant(PA, 100, True))
    await YearHistory(year_riot, db).run(steps(2 + 3))
    assert db.year_progress(GUILD_ID, YEAR)[PA] == (3, 2)
    pages = len(year_riot.pages)
    await YearHistory(year_riot, db).run(always)  # nouvel objet : rien n'est gardé en mémoire
    assert db.year_progress(GUILD_ID, YEAR)[PA] == (5, 0)
    assert len(year_riot.pages) == pages and set(year_riot.asked.values()) == {1}


async def test_remake_ignore(tracked_bot, db, year_riot) -> None:
    year_riot.add("EUW1_1", make_participant(PA, 100, False), gameDuration=200)
    await YearHistory(year_riot, db).run(always)
    assert games_of(db) == [] and db.year_pending_count() == 0


async def test_partie_introuvable_ou_cassee(tracked_bot, db, year_riot) -> None:
    for i in range(3):
        year_riot.add(f"EUW1_{i}", make_participant(PA, 100, True))
    year_riot.fail = {"EUW1_0": RiotAPIError(404, "gone"), "EUW1_1": RiotAPIError(500, "boom")}
    await YearHistory(year_riot, db).run(always)
    assert [g.match_id for g in games_of(db)] == ["EUW1_2"]
    assert db.year_pending_count() == 0  # le récap n'attend pas une partie perdue
    assert year_riot.asked == {"EUW1_0": 1, "EUW1_1": year_history.MAX_ATTEMPTS, "EUW1_2": 1}


@pytest.mark.parametrize("status", [0, 401, 403, 429])
async def test_panne_ne_perd_aucune_partie(tracked_bot, db, year_riot, status) -> None:
    year_riot.add("EUW1_1", make_participant(PA, 100, True))
    year_riot.fail["EUW1_1"] = RiotAPIError(status, "plus tard")
    await YearHistory(year_riot, db).run(steps(2 + 20))
    assert db.year_pending_count() == 1
    year_riot.fail.clear()
    await YearHistory(year_riot, db).run(always)
    assert len(games_of(db)) == 1


async def test_liste_en_echec_redemandee(tracked_bot, db, year_riot) -> None:
    year_riot.add("EUW1_1", make_participant(PB, 100, True))
    year_riot.fail_match_ids[PA] = RiotAPIError(503, "down")
    await YearHistory(year_riot, db).run(always)
    assert db.year_progress(GUILD_ID, YEAR) == {PA: None, PB: (1, 0)}  # Bob n'attend pas Alice
    year_riot.fail_match_ids.clear()
    await YearHistory(year_riot, db).run(always)
    assert db.year_progress(GUILD_ID, YEAR)[PA] == (0, 0)


async def test_changement_de_cle_en_cours(tracked_bot, db, year_riot) -> None:
    db.mark_all_stale()
    await YearHistory(year_riot, db).run(always)
    assert year_riot.pages == []


async def test_joueur_retire(tracked_bot, db, year_riot) -> None:
    db.add_player("Bob", "EUW", PB, GUILD_2)
    year_riot.add("EUW1_1", make_participant(PA, 100, True), make_participant(PB, 200, False))
    await YearHistory(year_riot, db).run(always)
    db.remove_player("Alice", "EUW", GUILD_ID)
    db.remove_player("Bob", "EUW", GUILD_ID)
    assert games_of(db) == []
    assert [g.puuid for g in games_of(db, GUILD_2)] == [PB]  # encore suivi ailleurs
    left = {r[0] for r in db.conn.execute("SELECT puuid FROM year_games UNION SELECT puuid FROM year_listed")}
    assert left == {PB}


@pytest.mark.parametrize("hour, night", [(0, False), (1, True), (7, True), (8, False), (21, False)])
def test_seulement_la_nuit(hour, night) -> None:
    assert is_night(datetime(2027, 1, 3, hour, 30, tzinfo=TIMEZONE)) is night


async def test_moitie_du_quota(monkeypatch) -> None:
    shared = RateLimiter([(20, 1.0), (100, 120.0)])
    quota = HalfQuota(shared)
    assert quota.own.limits == [(10, 1.0), (50, 120.0)]

    pauses = []

    async def sleep(seconds: float) -> None:
        pauses.append(seconds)
        shared._calls.clear()  # le suivi en direct s'est calmé

    for _ in range(19):
        await shared.acquire()
    assert shared.load() == pytest.approx(0.95)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    await quota.wait()
    assert pauses == [year_history.BUSY_PAUSE_S]


# ── Calculs ─────────────────────────────────────────────────
def game(puuid: str, n: int, win: bool, team: int = 100, **stats: Any) -> YearGame:
    values = {"deaths": 5, "pentas": 0, "champion": "Ahri", "duration": 1800} | stats
    return YearGame(puuid=puuid, match_id=f"EUW1_{n}", win=win, team_id=team, ended_at=NOON + n, **values)


def test_chiffres_du_recap() -> None:
    games = [game(PA, n, n in (0, 4), deaths=2, pentas=n == 0) for n in range(6)]
    games += [game(PB, 10 + n, True, champion="Zed", duration=3600) for n in range(3)]
    ranks = {PA: (Rank("GOLD", "I", 10), None), PB: (Rank("PLATINUM", "IV", 0), None)}
    recap = compute_recap([ALICE, BOB, PlayerRef("Absent", "EUW", "p")], games[::-1], ranks)

    assert (recap.games, recap.pentas, recap.playtime) == (9, 1, 6 * 1800 + 3 * 3600)
    assert recap.winrate == pytest.approx(5 / 9)
    assert recap.champion is not None and (recap.champion.key, recap.champion.games) == ("Ahri", 6)
    assert [p.ref for p in recap.players] == [BOB, ALICE]  # par rang final ; sans partie : omis
    worst = recap.top("losing_streak")
    assert worst is not None and (worst.ref, worst.losing_streak) == (ALICE, 3)
    assert recap.top("deaths").ref == BOB and recap.top("pentas").ref == ALICE  # type: ignore[union-attr]
    assert recap.cursed_duo is None


def test_non_classes_a_la_fin() -> None:
    games = [game(PA, 1, True), game(PB, 2, True)]
    iron = {PB: (Rank("IRON", "IV", None), None)}
    assert [p.ref for p in compute_recap([ALICE, BOB], games, iron).players] == [BOB, ALICE]


@pytest.mark.parametrize(
    "wins, losses, team, cursed",
    [
        (3, 7, 100, True),
        (3, 6, 100, False),  # trop peu de parties
        (5, 5, 100, False),  # pas maudit
        (3, 7, 200, False),  # adversaires
    ],
)
def test_duo_maudit(wins, losses, team, cursed) -> None:
    games = []
    for n in range(wins + losses):
        games += [game(PA, n, n < wins), game(PB, n, (n < wins) == (team == 100), team)]
    duo = compute_recap([ALICE, BOB], games, {}).cursed_duo
    assert (duo is not None) is cursed
    if duo is not None:
        assert (duo.players, duo.wins, duo.losses) == ((ALICE, BOB), wins, losses)


# ── Commande ────────────────────────────────────────────────
async def recap(bot, cmds, **options: Any) -> dict[str, Any]:
    interaction = FakeInteraction(bot, **options)
    await invoke(cmds, cmds.recap, interaction)
    (message,) = interaction.sent
    return message


async def test_carte_du_recap(tracked_bot, cmds, db, year_riot) -> None:
    for n in range(12):
        year_riot.add(
            f"EUW1_{n}", make_participant(PA, 100, n < 2), make_participant(PB, 100, n < 2, "Lux", deaths=9)
        )
    await YearHistory(year_riot, db).run(always)
    db.save_season_rank(SEASON, PA, QUEUE_RANKED_SOLO, Rank("GOLD", "II", 40, 100))
    db.save_season_rank(SEASON, PA, QUEUE_RANKED_FLEX, Rank("SILVER", "I", 5, 30))

    message = await recap(tracked_bot, cmds)
    assert files_of(message) == ["recap.png", "season.png"]
    numbers, ranks = embeds_of(message)
    assert "24 games" in numbers.description and "17% winrate" in numbers.description
    assert "**Pire série de défaites** : Alice (10 d'affilée)" in numbers.description
    assert "**Duo maudit** : Alice & Bob (2V 10D)" in numbers.description
    assert "**Le plus de morts** : Bob (108)" in numbers.description
    assert "pentas** :" not in numbers.description  # personne n'en a fait
    alice, bob = ranks.description.split("\n")
    assert alice == "**Alice** · Or II 40 LP · Flex Argent I · 12 games · 17%"
    assert bob.startswith("**Bob** · Non classé")
    assert texts_of(message) == []


async def test_recap_pas_pret(tracked_bot, cmds, db, year_riot) -> None:
    assert "0 %" in (await recap(tracked_bot, cmds))["content"]
    for i in range(4):
        year_riot.add(f"EUW1_{i}", make_participant(PA, 100, True))
    await YearHistory(year_riot, db).run(steps(2 + 1))
    # Alice : 1 partie sur 4. Bob, sans partie, est complet, mais un récap vide n'aurait pas de sens.
    assert "62 %" in (await recap(tracked_bot, cmds))["content"]


async def test_partie_en_echec_n_est_pas_attendue(tracked_bot, cmds, db, year_riot) -> None:
    for i in range(2):
        year_riot.add(f"EUW1_{i}", make_participant(PA, 100, True))
    year_riot.fail["EUW1_0"] = RiotAPIError(500, "boom")
    await YearHistory(year_riot, db).run(steps(2 + 2))
    assert db.year_pending_count() == 1  # sera réessayée
    message = await recap(tracked_bot, cmds)
    assert files_of(message) == ["recap.png", "season.png"] and texts_of(message) == []


async def test_joueur_ajoute_apres_coup(tracked_bot, cmds, db, year_riot) -> None:
    year_riot.add("EUW1_1", make_participant(PA, 100, True))
    await YearHistory(year_riot, db).run(always)
    db.add_player("Chloe", "EUW", "puuid-C", GUILD_ID)
    (footer,) = texts_of(await recap(tracked_bot, cmds))
    assert "Sans compter 1 joueur(s)" in footer

    # Ses parties sont maintenant dans la file, derrière celles des autres serveurs.
    year_riot.add("EUW1_2", make_participant("puuid-C", 100, True))
    await YearHistory(year_riot, db).run(steps(1))
    assert db.year_progress(GUILD_ID, YEAR)["puuid-C"] == (0, 1)
    message = await recap(tracked_bot, cmds)
    assert "Sans compter 1 joueur(s)" in texts_of(message)[0]
    assert "1 games" in embeds_of(message)[0].description


async def test_recap_vide(tracked_bot, cmds, db, year_riot) -> None:
    await YearHistory(year_riot, db).run(always)
    assert "Aucune game en 2026" in (await recap(tracked_bot, cmds))["content"]
    assert "Aucun joueur suivi" in (await recap(tracked_bot, cmds, guild_id=GUILD_2))["content"]
